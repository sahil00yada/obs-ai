"""
Tests for core business logic:
- Z-score anomaly detection (detector.py)
- Baseline management: nightly batch + EMA update (baseline.py)
- Encryption utilities (encryption.py)

These are unit/integration tests that call functions directly
(not via HTTP) to verify invariants independently of the API layer.
"""
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from app.models.observability import (
    AnomalyEvent,
    Baseline,
    FeedbackAction,
    Incident,
    IncidentStatus,
    MetricWindow,
)
from app.models.service import ServiceSensitivity
from tests.conftest import create_service, create_vertical, make_auth_headers


# ═══════════════════════════════════════════════════════════════════════════════
# Baseline — Nightly Batch
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_nightly_baseline_batch_creates_baselines(db, owner):
    from app.core.baseline import run_nightly_baseline_batch

    v = await create_vertical(db, owner["org"].id, "baseline-batch-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "baseline-batch-svc")

    # Create enough MetricWindow rows to trigger baseline computation (>= 3 in same bucket)
    now = datetime.now(timezone.utc)
    for i in range(5):
        # All in the same weekday/hour/minute_bucket (stagger by weeks)
        ts = now - timedelta(days=i * 7)
        db.add(MetricWindow(
            service_id=svc.id,
            metric_name="latency_p50",
            window_start=ts,
            p50=100.0 + i * 5,
            p95=150.0,
            std_dev=10.0,
        ))
    await db.commit()

    await run_nightly_baseline_batch(db)

    baselines_r = await db.execute(
        select(Baseline).where(Baseline.service_id == svc.id)
    )
    baselines = baselines_r.scalars().all()
    assert len(baselines) >= 1
    b = baselines[0]
    assert b.p50 > 0
    assert b.std_dev > 0
    assert b.sample_count >= 3


@pytest.mark.asyncio
async def test_nightly_baseline_batch_requires_min_3_samples(db, owner):
    from app.core.baseline import run_nightly_baseline_batch

    v = await create_vertical(db, owner["org"].id, "min-sample-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "min-sample-svc")

    # Only 2 windows — below minimum threshold
    now = datetime.now(timezone.utc)
    for i in range(2):
        db.add(MetricWindow(
            service_id=svc.id, metric_name="req_rate",
            window_start=now - timedelta(days=i * 7),
            p50=50.0, p95=80.0, std_dev=5.0,
        ))
    await db.commit()

    await run_nightly_baseline_batch(db)

    baselines_r = await db.execute(select(Baseline).where(Baseline.service_id == svc.id))
    assert baselines_r.scalars().all() == []


@pytest.mark.asyncio
async def test_nightly_baseline_batch_upserts_existing(db, owner):
    from app.core.baseline import run_nightly_baseline_batch

    v = await create_vertical(db, owner["org"].id, "upsert-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "upsert-svc")

    now = datetime.now(timezone.utc)
    for i in range(5):
        db.add(MetricWindow(
            service_id=svc.id, metric_name="errors",
            window_start=now - timedelta(days=i * 7),
            p50=float(i * 10), p95=float(i * 15), std_dev=2.0,
        ))
    await db.commit()

    # Run twice — second run should update, not create new rows
    await run_nightly_baseline_batch(db)
    await run_nightly_baseline_batch(db)

    baselines_r = await db.execute(select(Baseline).where(Baseline.service_id == svc.id))
    baselines = baselines_r.scalars().all()
    # Should have exactly 1 baseline (same bucket, upserted)
    assert len(baselines) == 1


# ═══════════════════════════════════════════════════════════════════════════════
# Baseline — EMA Update
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_ema_update_dismissed_moves_baseline_faster(db, owner):
    """DISMISSED (alpha=0.15) should shift p50 more than CONFIRMED (alpha=0.05)."""
    from app.core.baseline import apply_ema_update, ALPHA_DISMISSED, ALPHA_CONFIRMED

    v = await create_vertical(db, owner["org"].id, "ema-dis-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "ema-dis-svc")

    now = datetime.now(timezone.utc)

    # Create baseline
    baseline = Baseline(
        service_id=svc.id, metric_name="latency",
        weekday=now.weekday(), hour=now.hour, minute_bucket=(now.minute // 5) * 5,
        p50=100.0, p95=150.0, std_dev=10.0,
    )
    db.add(baseline)

    # Create anomaly event (observed 200 vs expected 100)
    anomaly = AnomalyEvent(
        service_id=svc.id, metric_name="latency",
        z_score=5.0, observed_value=200.0, expected_value=100.0,
        detected_at=now,
    )
    db.add(anomaly)
    await db.flush()

    # Create incident linked to anomaly
    incident = Incident(
        service_id=svc.id, anomaly_event_id=anomaly.id,
        status=IncidentStatus.OPEN,
    )
    db.add(incident)
    await db.commit()
    await db.refresh(incident)

    initial_p50 = baseline.p50

    await apply_ema_update(incident, FeedbackAction.DISMISSED, db)
    dismissed_p50 = baseline.p50
    dismissed_shift = abs(dismissed_p50 - initial_p50)

    # Reset baseline
    baseline.p50 = initial_p50
    await db.commit()

    await apply_ema_update(incident, FeedbackAction.CONFIRMED, db)
    confirmed_p50 = baseline.p50
    confirmed_shift = abs(confirmed_p50 - initial_p50)

    assert dismissed_shift > confirmed_shift


@pytest.mark.asyncio
async def test_ema_update_caps_at_40_percent(db, owner):
    """EMA update should not shift p50 by more than 40%."""
    from app.core.baseline import apply_ema_update, MAX_EMA_CHANGE

    v = await create_vertical(db, owner["org"].id, "ema-cap-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "ema-cap-svc")

    now = datetime.now(timezone.utc)
    baseline = Baseline(
        service_id=svc.id, metric_name="req_rate",
        weekday=now.weekday(), hour=now.hour, minute_bucket=(now.minute // 5) * 5,
        p50=100.0, p95=200.0, std_dev=5.0,
    )
    db.add(baseline)

    anomaly = AnomalyEvent(
        service_id=svc.id, metric_name="req_rate",
        z_score=20.0, observed_value=10000.0, expected_value=100.0,  # extreme outlier
        detected_at=now,
    )
    db.add(anomaly)
    await db.flush()

    incident = Incident(
        service_id=svc.id, anomaly_event_id=anomaly.id,
        status=IncidentStatus.OPEN,
    )
    db.add(incident)
    await db.commit()
    await db.refresh(incident)

    original_p50 = baseline.p50
    await apply_ema_update(incident, FeedbackAction.DISMISSED, db)

    shift_pct = abs(baseline.p50 - original_p50) / original_p50
    assert shift_pct <= MAX_EMA_CHANGE + 0.001  # small float tolerance


@pytest.mark.asyncio
async def test_ema_update_no_op_when_no_anomaly_event(db, owner):
    """If incident has no anomaly_event_id, EMA update should silently no-op."""
    from app.core.baseline import apply_ema_update

    v = await create_vertical(db, owner["org"].id, "ema-noop-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "ema-noop-svc")

    incident = Incident(service_id=svc.id, status=IncidentStatus.OPEN)
    db.add(incident)
    await db.commit()
    await db.refresh(incident)

    # Should not raise
    await apply_ema_update(incident, FeedbackAction.CONFIRMED, db)


# ═══════════════════════════════════════════════════════════════════════════════
# Detector — Z-Score Logic
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_detection_creates_anomaly_and_incident(db, owner, redis_mock):
    """
    Full detection cycle: 3 consecutive windows above threshold → anomaly + incident.
    LLM and Slack calls are mocked.
    """
    import app.database as db_module
    db_module.redis_client = redis_mock

    from app.core.detector import _detect

    v = await create_vertical(db, owner["org"].id, "detect-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "detect-svc")

    now = datetime.now(timezone.utc)

    # Create baseline for this metric
    baseline = Baseline(
        service_id=svc.id, metric_name="error_rate",
        weekday=now.weekday(), hour=now.hour, minute_bucket=(now.minute // 5) * 5,
        p50=10.0, std_dev=1.0, p95=15.0,
    )
    db.add(baseline)

    # Create 3 windows with p50 far above baseline (z > 3.0 for MEDIUM sensitivity)
    for i in range(3):
        db.add(MetricWindow(
            service_id=svc.id, metric_name="error_rate",
            window_start=now - timedelta(seconds=30 * (3 - i)),
            p50=100.0,  # z = (100-10)/1 = 90, well above any threshold
            p95=120.0, std_dev=5.0,
        ))
    await db.commit()

    with patch("app.core.detector._enrich_incident", new_callable=AsyncMock):
        with patch("app.core.detector.asyncio") as mock_asyncio:
            mock_asyncio.create_task = lambda coro: coro.close() or MagicMock()
            await _detect(db)

    # Should have created an AnomalyEvent
    anomaly_r = await db.execute(
        select(AnomalyEvent).where(AnomalyEvent.service_id == svc.id)
    )
    anomaly = anomaly_r.scalar_one_or_none()
    assert anomaly is not None
    assert abs(anomaly.z_score) > 3.0


@pytest.mark.asyncio
async def test_detection_skips_when_no_baseline(db, owner):
    """If there's no baseline for a metric, detection should not create anomaly."""
    import app.database as db_module

    from app.core.detector import _detect

    v = await create_vertical(db, owner["org"].id, "no-baseline-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "no-baseline-svc")

    now = datetime.now(timezone.utc)
    db.add(MetricWindow(
        service_id=svc.id, metric_name="req_count",
        window_start=now - timedelta(seconds=10),
        p50=999.0, p95=1200.0, std_dev=1.0,
    ))
    await db.commit()

    await _detect(db)

    anomaly_r = await db.execute(
        select(AnomalyEvent).where(AnomalyEvent.service_id == svc.id)
    )
    assert anomaly_r.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_detection_deduplicates_within_15_min(db, owner, redis_mock):
    """A second detection within 15 minutes for the same metric should be suppressed."""
    import app.database as db_module
    db_module.redis_client = redis_mock

    from app.core.detector import _detect

    v = await create_vertical(db, owner["org"].id, "dedup-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "dedup-svc")

    now = datetime.now(timezone.utc)
    baseline = Baseline(
        service_id=svc.id, metric_name="cpu",
        weekday=now.weekday(), hour=now.hour, minute_bucket=(now.minute // 5) * 5,
        p50=10.0, std_dev=1.0, p95=15.0,
    )
    db.add(baseline)

    # Pre-existing open anomaly within 15 min
    existing_anomaly = AnomalyEvent(
        service_id=svc.id, metric_name="cpu",
        z_score=5.0, observed_value=100.0, expected_value=10.0,
        detected_at=now - timedelta(minutes=5),
        resolved_at=None,  # still open
    )
    db.add(existing_anomaly)

    for i in range(3):
        db.add(MetricWindow(
            service_id=svc.id, metric_name="cpu",
            window_start=now - timedelta(seconds=30 * (3 - i)),
            p50=100.0, p95=120.0, std_dev=5.0,
        ))
    await db.commit()

    with patch("app.core.detector._enrich_incident", new_callable=AsyncMock):
        with patch("app.core.detector.asyncio") as mock_asyncio:
            mock_asyncio.create_task = lambda coro: coro.close() or MagicMock()
            await _detect(db)

    # Should still be only 1 anomaly (the pre-existing one)
    anomaly_r = await db.execute(
        select(AnomalyEvent).where(AnomalyEvent.service_id == svc.id)
    )
    anomalies = anomaly_r.scalars().all()
    assert len(anomalies) == 1


@pytest.mark.asyncio
async def test_detection_severity_from_zscore(db, owner, redis_mock):
    """P1 if z > 5, P2 if z > 4, P3 if z > 3, P4 otherwise."""
    import app.database as db_module
    db_module.redis_client = redis_mock

    from app.core.detector import _detect
    from app.models.observability import IncidentSeverity

    v = await create_vertical(db, owner["org"].id, "sev-detect-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "sev-detect-svc")

    now = datetime.now(timezone.utc)
    # std_dev=1, p50=0 → z = observed_value. Use p50=60 → z=60 (definitely P1)
    baseline = Baseline(
        service_id=svc.id, metric_name="mem",
        weekday=now.weekday(), hour=now.hour, minute_bucket=(now.minute // 5) * 5,
        p50=0.0, std_dev=1.0, p95=5.0,
    )
    db.add(baseline)

    for i in range(3):
        db.add(MetricWindow(
            service_id=svc.id, metric_name="mem",
            window_start=now - timedelta(seconds=30 * (3 - i)),
            p50=60.0, p95=70.0, std_dev=1.0,
        ))
    await db.commit()

    with patch("app.core.detector._enrich_incident", new_callable=AsyncMock):
        with patch("app.core.detector.asyncio") as mock_asyncio:
            mock_asyncio.create_task = lambda coro: coro.close() or MagicMock()
            await _detect(db)

    incident_r = await db.execute(
        select(Incident).where(Incident.service_id == svc.id)
    )
    incident = incident_r.scalar_one_or_none()
    assert incident is not None
    assert incident.severity == IncidentSeverity.P1  # z=60 > 5


@pytest.mark.asyncio
async def test_detection_sensitivity_threshold_high(db, owner, redis_mock):
    """HIGH sensitivity service triggers at lower z-score (2.5)."""
    import app.database as db_module
    db_module.redis_client = redis_mock

    from app.core.detector import _detect
    from app.models.service import ServiceSensitivity

    v = await create_vertical(db, owner["org"].id, "high-sens-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "high-sens-svc", sensitivity="HIGH")

    now = datetime.now(timezone.utc)
    # z = 3.0 (above HIGH threshold of 2.5 but below LOW threshold of 3.5)
    baseline = Baseline(
        service_id=svc.id, metric_name="net",
        weekday=now.weekday(), hour=now.hour, minute_bucket=(now.minute // 5) * 5,
        p50=10.0, std_dev=1.0, p95=13.0,
    )
    db.add(baseline)

    for i in range(2):  # HIGH sensitivity only needs 2 windows
        db.add(MetricWindow(
            service_id=svc.id, metric_name="net",
            window_start=now - timedelta(seconds=30 * (2 - i)),
            p50=13.0, p95=15.0, std_dev=1.0,  # z = (13-10)/1 = 3.0
        ))
    await db.commit()

    with patch("app.core.detector._enrich_incident", new_callable=AsyncMock):
        with patch("app.core.detector.asyncio") as mock_asyncio:
            mock_asyncio.create_task = lambda coro: coro.close() or MagicMock()
            await _detect(db)

    anomaly_r = await db.execute(
        select(AnomalyEvent).where(AnomalyEvent.service_id == svc.id)
    )
    anomaly = anomaly_r.scalar_one_or_none()
    assert anomaly is not None


@pytest.mark.asyncio
async def test_detection_low_sensitivity_not_triggered_at_low_zscore(db, owner, redis_mock):
    """LOW sensitivity requires z > 3.5 and 2 windows. z=3.0 should NOT trigger."""
    import app.database as db_module
    db_module.redis_client = redis_mock

    from app.core.detector import _detect

    v = await create_vertical(db, owner["org"].id, "low-sens-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "low-sens-svc", sensitivity="LOW")

    now = datetime.now(timezone.utc)
    baseline = Baseline(
        service_id=svc.id, metric_name="disk",
        weekday=now.weekday(), hour=now.hour, minute_bucket=(now.minute // 5) * 5,
        p50=10.0, std_dev=1.0, p95=13.0,
    )
    db.add(baseline)

    for i in range(2):
        db.add(MetricWindow(
            service_id=svc.id, metric_name="disk",
            window_start=now - timedelta(seconds=30 * (2 - i)),
            p50=13.0, p95=15.0, std_dev=1.0,  # z = 3.0, below LOW threshold of 3.5
        ))
    await db.commit()

    await _detect(db)

    anomaly_r = await db.execute(
        select(AnomalyEvent).where(AnomalyEvent.service_id == svc.id)
    )
    assert anomaly_r.scalar_one_or_none() is None


# ═══════════════════════════════════════════════════════════════════════════════
# Encryption Unit Tests
# ═══════════════════════════════════════════════════════════════════════════════

def test_encrypt_decrypt_roundtrip():
    from app.services.encryption import encrypt_key, decrypt_key
    plaintext = "ghp_secret_github_pat_token_here"
    encrypted = encrypt_key(plaintext)
    assert encrypted != plaintext
    decrypted = decrypt_key(encrypted)
    assert decrypted == plaintext


def test_encrypt_different_each_time():
    """Fernet uses random IV — same plaintext should produce different ciphertexts."""
    from app.services.encryption import encrypt_key
    p = "same-secret"
    assert encrypt_key(p) != encrypt_key(p)


def test_decrypt_invalid_ciphertext_returns_as_is():
    """Fallback: if ciphertext is garbage, return it as-is."""
    from app.services.encryption import decrypt_key
    result = decrypt_key("not-valid-ciphertext")
    assert result == "not-valid-ciphertext"
