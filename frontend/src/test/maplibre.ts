// Stands in for maplibre-gl in tests: jsdom has no WebGL, and Jest cannot load the ESM package.
export const Map = jest.fn();
export const NavigationControl = jest.fn();
export const ScaleControl = jest.fn();
export const setWorkerUrl = jest.fn();
export class GPUInitializationError extends Error {}
