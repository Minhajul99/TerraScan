import type { Position } from "geojson";
import { type Map as MapLibre, type MapMouseEvent, Marker } from "maplibre-gl";
import { useEffect, useEffectEvent, useRef } from "react";

import { addCorner, canFinish, finish, moveCorner, outlineOf, type Sketch } from "../area/sketch";
import { showSketch } from "./layers";

const NEAR = 14; // px, as large as the handle of a corner

interface Drawing {
  sketch: Sketch | null;
  /** Where the next corner would go, null without a mouse on the map. */
  pointer: Position | null;
  onSketch: (sketch: Sketch) => void;
  onPointer: (at: Position | null) => void;
}

/** Draws the sketch, and turns what the user does on the map into the next one. */
export function useSketch(map: MapLibre | null, { sketch, pointer, ...on }: Drawing): void {
  const handles = useRef<Marker[]>([]);
  const drawing = sketch !== null;

  const onSketch = useEffectEvent((next: Sketch) => {
    on.onSketch(next);
  });
  const onPointer = useEffectEvent((at: Position | null) => {
    if (!sketch?.closed) on.onPointer(at);
  });
  const onClick = useEffectEvent((event: MapMouseEvent) => {
    if (!map || !sketch || sketch.closed) return;
    const isNear = (corner: Position | undefined) =>
      corner !== undefined && map.project(corner as [number, number]).dist(event.point) < NEAR;
    if (canFinish(sketch) && isNear(sketch.corners[0])) onSketch(finish(sketch));
    // The second click of a double click is on the same place.
    else if (!isNear(sketch.corners.at(-1))) onSketch(addCorner(sketch, placeOf(event)));
  });
  const onDoubleClick = useEffectEvent(() => {
    if (sketch) onSketch(finish(sketch));
  });
  const onDrag = useEffectEvent((index: number, handle: Marker) => {
    const { lng, lat } = handle.getLngLat();
    if (sketch) onSketch(moveCorner(sketch, index, [lng, lat]));
  });

  useEffect(() => {
    if (!map || !drawing) return;
    const container = map.getContainer();
    const listeners = [
      map.on("click", (event) => {
        onClick(event);
      }),
      map.on("dblclick", () => {
        onDoubleClick();
      }),
      map.on("mousemove", (event) => {
        onPointer(placeOf(event));
      }),
      map.on("mouseout", () => {
        onPointer(null);
      }),
    ];
    map.doubleClickZoom.disable();
    container.classList.add("drawing");
    return () => {
      for (const listener of listeners) listener.unsubscribe();
      for (const handle of handles.current) handle.remove();
      handles.current = [];
      map.doubleClickZoom.enable();
      container.classList.remove("drawing");
      showSketch(map, null);
    };
  }, [map, drawing]);

  useEffect(() => {
    if (map && sketch) showSketch(map, outlineOf(sketch, pointer));
  }, [map, sketch, pointer]);

  // The handles stay the same while one of them is dragged.
  useEffect(() => {
    if (!map || !sketch) return;
    const { corners } = sketch;
    for (const handle of handles.current.splice(corners.length)) handle.remove();
    for (const [index, corner] of corners.entries()) {
      const at = corner as [number, number];
      const there = handles.current[index];
      if (there) there.setLngLat(at);
      else {
        const element = document.createElement("div");
        element.className = "corner";
        const handle = new Marker({ element, draggable: true }).setLngLat(at).addTo(map);
        handle.on("drag", () => {
          onDrag(index, handle);
        });
        handles.current.push(handle);
      }
    }
    // The first corner invites a click that finishes the shape.
    handles.current[0]?.getElement().classList.toggle("ends", canFinish(sketch));
  }, [map, sketch]);
}

function placeOf({ lngLat }: MapMouseEvent): Position {
  return [lngLat.lng, lngLat.lat];
}
