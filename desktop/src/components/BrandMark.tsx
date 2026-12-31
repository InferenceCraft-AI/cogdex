import logo from "../assets/cogdex-mark.png";

/** The glass mark disappears on light, so there it sits on a dark tile, like the app icon. */
export function BrandMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <span
      className={`${className} block shrink-0 rounded-[22%] bg-[#111312] p-[3px] [:root[data-theme=dark]_&]:bg-transparent [:root[data-theme=dark]_&]:p-0`}
    >
      <img src={logo} alt="Cogdex" className="h-full w-full object-contain" draggable={false} />
    </span>
  );
}
