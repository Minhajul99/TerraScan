/** A piece of colour next to its name. The name says what it is, so readers skip this. */
export function Swatch({ colour }: { colour: string | undefined }) {
  return <span className="swatch" aria-hidden style={{ background: colour }} />;
}
