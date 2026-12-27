import logo from "../assets/cogdex-mark.png";

/** Glass C-d mark on a transparent background. Below ~32px use cogdex-mark-small.svg instead. */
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
