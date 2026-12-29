import { useEffect, useRef, useState } from "react";
import { avatarPhoto } from "../avatars";
import { clearProfilePhoto, fetchProfilePhoto, saveProfilePhoto } from "../api";
import { AvatarPicker } from "./AvatarPicker";
import { Icon } from "./Icon";
import { PhotoCropDialog } from "./PhotoCropDialog";

type Props = {
  onToast: (message: string, kind?: "ok" | "bad") => void;
};

export function ProfileButton({ onToast }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [photo, setPhoto] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [cropFile, setCropFile] = useState<File | null>(null);

  useEffect(() => {
    const load = () => {
      void fetchProfilePhoto()
        .then(setPhoto)
        .catch(() => setPhoto(null));
    };
    load();
    window.addEventListener("cogdex-data-erased", load);
    return () => window.removeEventListener("cogdex-data-erased", load);
  }, []);

  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("click", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  function onPick(file: File | undefined) {
    if (!file) return;
    setOpen(false);
    setCropFile(file);
  }

  async function onUseCrop(next: string) {
    await saveProfilePhoto(next);
    setPhoto(next);
    setCropFile(null);
    onToast("Photo saved on this Mac");
  }

  async function onFace(src: string) {
    try {
      const next = await avatarPhoto(src);
      await saveProfilePhoto(next);
      setPhoto(next);
      setOpen(false);
      onToast("Face saved on this Mac");
    } catch (error) {
      onToast(error instanceof Error ? error.message : "Couldn't save that face", "bad");
    }
  }

  async function onRemove() {
    try {
      await clearProfilePhoto();
      setPhoto(null);
      setOpen(false);
      onToast("Photo removed");
    } catch (error) {
      onToast(error instanceof Error ? error.message : "Couldn't remove the photo", "bad");
    }
  }

  return (
    <div className="relative">
      <input
        ref={inputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          onPick(file);
        }}
      />
      <button
        type="button"
        title="Your photo"
        aria-label="Your photo"
        onClick={(event) => {
          event.stopPropagation();
          setOpen((v) => !v);
        }}
        className="flex h-8 w-8 items-center justify-center overflow-hidden rounded-full border border-outline-variant/20 bg-surface-container-highest text-on-surface-variant shadow-sm transition hover:border-outline-variant/40 hover:text-on-surface"
      >
        {photo ? (
          <img src={photo} alt="" className="h-full w-full object-cover" />
        ) : (
          <Icon name="person" className="text-[18px]" />
        )}
      </button>
      {open && (
        <div
          className="absolute bottom-10 left-0 z-50 w-56 overflow-hidden rounded-xl border border-outline-variant/20 bg-surface-container py-1 shadow-lg"
          onClick={(event) => event.stopPropagation()}
        >
          <p className="px-3 pb-1 pt-1.5 text-xs font-medium text-on-surface-variant">Choose a face</p>
          <AvatarPicker onPick={(src) => void onFace(src)} />
          <div className="mb-1 border-t border-outline-variant/60" />
          <button
            type="button"
            className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-on-surface hover:bg-surface-container-high"
            onClick={() => inputRef.current?.click()}
          >
            <Icon name="add_a_photo" className="text-[16px]" />
            {photo ? "Use a different photo…" : "Use my own photo…"}
          </button>
          {photo && (
            <button
              type="button"
              className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-on-surface-variant hover:bg-surface-container-high"
              onClick={() => void onRemove()}
            >
              <Icon name="close" className="text-[16px]" />
              Remove
            </button>
          )}
        </div>
      )}
      {cropFile && (
        <PhotoCropDialog file={cropFile} onCancel={() => setCropFile(null)} onUse={onUseCrop} />
      )}
    </div>
  );
}
