import { create } from 'zustand';

interface UIState {
  toastedNavKeys: Set<string>;
  markNavToasted: (key: string) => void;
  hasToastedNav: (key: string) => boolean;
}

export const useUIStore = create<UIState>((set, get) => ({
  toastedNavKeys: new Set(),

  markNavToasted: (key) =>
    set((state) => ({ toastedNavKeys: new Set(state.toastedNavKeys).add(key) })),

  hasToastedNav: (key) => get().toastedNavKeys.has(key),
}));
