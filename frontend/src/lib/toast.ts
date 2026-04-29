import { toast as sonner } from 'sonner';

interface ToastOptions {
  description?: string;
  duration?: number;
}

/**
 * Centralised toast wrapper. All app toasts go through here so:
 *   - Styling is consistent and type-driven
 *   - Switching the underlying library later is a one-file change
 *   - Callers never import from 'sonner' directly
 */
export const toast = {
  success: (title: string, opts?: ToastOptions) =>
    sonner.success(title, opts),

  error: (title: string, opts?: ToastOptions) =>
    sonner.error(title, opts),

  warning: (title: string, opts?: ToastOptions) =>
    sonner.warning(title, opts),

  info: (title: string, opts?: ToastOptions) =>
    sonner.info(title, opts),
};
