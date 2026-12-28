import logo from "../assets/cogdex-mark-small.svg";

/** Has its own dark tile, so it reads on light and dark. The glass mark disappears on light. */
export function BrandMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <img
      src={logo}
      alt="Cogdex"
      className={`${className} object-contain`}
      draggable={false}
    />
  );
}
