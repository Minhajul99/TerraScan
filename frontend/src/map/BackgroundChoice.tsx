import { type Background, BACKGROUNDS } from "./basemap";

interface Props {
  shown: Background;
  onShow: (background: Background) => void;
}

/** What lies under the results. On a small map only its icon is visible, and still a list. */
export function BackgroundChoice({ shown, onShow }: Props) {
  return (
    <label className="background">
      <svg viewBox="0 0 24 24" aria-hidden>
        <path d="M12 3 2.5 8.5 12 14l9.5-5.5z" />
        <path d="m2.5 13 9.5 5.5 9.5-5.5" />
      </svg>
      <span>Background</span>
      <select
        value={shown}
        onChange={(event) => {
          const picked = BACKGROUNDS.find(({ name }) => name === event.target.value);
          if (picked) onShow(picked.name);
        }}
      >
        {BACKGROUNDS.map(({ name, title }) => (
          <option key={name} value={name}>
            {title}
          </option>
        ))}
      </select>
    </label>
  );
}
