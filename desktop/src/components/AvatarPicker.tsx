import { AVATARS } from "../avatars";

export function AvatarPicker({ onPick }: { onPick: (src: string) => void }) {
  return (
    <div role="group" aria-label="Choose a face" className="grid grid-cols-4 gap-2 px-3 pb-2 pt-1">
      {AVATARS.map((avatar) => (
        <button
          key={avatar.id}
          type="button"
          title={avatar.label}
          aria-label={avatar.label}
          onClick={() => onPick(avatar.src)}
          className="h-10 w-10 overflow-hidden rounded-full border border-outline-variant transition hover:scale-110 hover:border-primary"
        >
          <img src={avatar.src} alt="" className="h-full w-full" />
        </button>
      ))}
    </div>
  );
}
