import { type Map as MapLibre, Popup } from "maplibre-gl";
import { type ReactNode, useEffect, useEffectEvent, useState } from "react";
import { createPortal } from "react-dom";

const SMALL = 640; // px, the width of a map with less room
const KEY = 272; // px, the width of the map key on the right of a larger map
const SHIFT = 8; // px to the left, away from the buttons
const EDGE = 20; // px between the place and the lower edge of a small map

interface Props {
  map: MapLibre;
  lng: number;
  lat: number;
  onClose: () => void;
  children: ReactNode;
}

/** A note that belongs to a place and moves with the map. */
export function MapPopup({ map, lng, lat, onClose, children }: Props) {
  const [content] = useState(() => document.createElement("div"));
  const closed = useEffectEvent(onClose);
  useEffect(() => {
    const { clientWidth, clientHeight } = map.getContainer();
    const small = clientWidth < SMALL;
    const popup = new Popup({
      closeOnClick: false,
      maxWidth: "17rem",
      // The key lies on top of the note, so the note opens away from it.
      ...(small ? { anchor: "bottom" } : { padding: { right: KEY } }),
    })
      .setLngLat([lng, lat])
      .setDOMContent(content)
      .addTo(map);
    if (small) {
      // The key is at the top. Move the place down, so that the note fits in between.
      map.easeTo({ center: [lng, lat], offset: [-SHIFT, clientHeight / 2 - EDGE] });
    }
    const listener = popup.on("close", () => {
      closed();
    });
    return () => {
      listener.unsubscribe(); // moving it to another place is not closing it
      popup.remove();
    };
  }, [map, lng, lat, content]);
  return createPortal(children, content);
}
