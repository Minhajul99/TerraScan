// Stands in for maplibre-gl in tests: jsdom has no WebGL, and Jest cannot load the ESM package.
export const Map = jest.fn();
export const NavigationControl = jest.fn();
export const ScaleControl = jest.fn();
export const setWorkerUrl = jest.fn();
export class GPUInitializationError extends Error {}

type Listener = () => void;

/** What markers and notes have in common. Tests can start their events with fire(). */
class OnMap {
  static all: OnMap[] = [];
  at: [number, number] = [0, 0];
  element: HTMLElement;
  private listeners: Record<string, Listener> = {};

  constructor(element?: unknown) {
    this.element = element instanceof HTMLElement ? element : document.createElement("div");
    OnMap.all.push(this);
  }
  setLngLat(at: [number, number]) {
    this.at = at;
    return this;
  }
  getLngLat() {
    return { lng: this.at[0], lat: this.at[1] };
  }
  getElement() {
    return this.element;
  }
  addTo() {
    document.body.append(this.element);
    return this;
  }
  on(name: string, listener: Listener) {
    this.listeners[name] = listener;
    return {
      unsubscribe: () => {
        this.listeners = {};
      },
    };
  }
  fire(name: string) {
    this.listeners[name]?.();
  }
  remove() {
    this.element.remove();
    OnMap.all = OnMap.all.filter((one) => one !== this);
  }
}

export class Marker extends OnMap {
  constructor({ element }: { element: HTMLElement }) {
    super(element);
  }
}

export class Popup extends OnMap {
  setDOMContent(content: Node) {
    this.element.append(content);
    return this;
  }
}
