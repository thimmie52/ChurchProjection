import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import "./screen.css";
import { isVideo, type Playback, type Position, type Slide, type Theme } from "./types";

// Only fonts that come with Windows, macOS or Linux, so nothing is downloaded during a service.
export const FONTS: Record<Theme["font"], [name: string, stack: string]> = {
  serif: ["Classic serif", '"Iowan Old Style", "Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif'],
  georgia: ["Georgia", 'Georgia, "DejaVu Serif", serif'],
  sans: ["Clean sans", '"Segoe UI", "Helvetica Neue", Arial, system-ui, sans-serif'],
  rounded: ["Friendly sans", '"Trebuchet MS", Verdana, "DejaVu Sans", sans-serif'],
  condensed: ["Condensed", '"Arial Narrow", "Roboto Condensed", Impact, "Liberation Sans Narrow", sans-serif'],
};

interface Props {
  slide: Slide | null;
  theme: Omit<Theme, "id">;
  position: Position;
  playback?: Playback;
  loopVideo?: boolean;
  sound?: boolean;
  onEnded?: (run: number) => void;
  onMuted?: () => void;
}

/** One projected slide, with the text as large as fits. */
export function Screen({ slide, theme, position, playback, loopVideo, sound, onEnded, onMuted }: Props) {
  const screen = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const [broken, setBroken] = useState("");

  const full = position === "full";
  const media = !theme.transparent && theme.media && theme.media !== broken ? theme.media : "";
  const hasText = Boolean(slide && (slide.verses || slide.text || slide.heading));
  const style = {
    "--bg": theme.transparent ? "transparent" : theme.background, "--ink": theme.ink, "--ref": theme.accent, "--dim": theme.dim / 100,
    "--font": FONTS[theme.font][1], "--align": theme.align,
  } as CSSProperties;

  useLayoutEffect(() => {
    const fit = () => {
      const slideBox = box.current;
      const height = screen.current?.clientHeight;
      if (!slideBox || !height) return;
      slideBox.style.setProperty("--ref-min", `${height * 0.035}px`);
      const fits = (px: number) => {
        slideBox.style.fontSize = `${px}px`;
        return slideBox.scrollHeight <= slideBox.clientHeight && slideBox.scrollWidth <= slideBox.clientWidth;
      };
      let low = 2;
      let high = (height * (full ? 0.1 : 0.07) * theme.size) / 100;
      if (fits(high)) return;
      for (let i = 0; i < 12; i++) {
        const middle = (low + high) / 2;
        if (fits(middle)) low = middle; else high = middle;
      }
      fits(low);
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(screen.current!);
    return () => observer.disconnect();
  }, [slide, full, theme]);

  const classes = ["screen", position, theme.bold && "bold", theme.uppercase && "uppercase", theme.shadow && "shadow", theme.transparent && "transparent"];
  return (
    <div ref={screen} className={classes.filter(Boolean).join(" ")} style={style}>
      {media && (isVideo(media)
        ? <video key={media} className="backdrop" src={`/media/backgrounds/${media}`} autoPlay muted loop playsInline onError={() => setBroken(media)} />
        : <img key={media} className="backdrop" src={`/media/backgrounds/${media}`} alt="" onError={() => setBroken(media)} />)}
      {full && (media || (theme.transparent && hasText)) && <div className="shade" />}
      {!full && hasText && (media || theme.transparent
        ? <div className="strip" style={{ background: theme.strip || "#000", opacity: "var(--dim)" }} />
        : theme.strip && <div className="strip" style={{ background: theme.strip }} />)}
      {slide?.image && <img className="picture" src={`/media/slides/${slide.image}`} alt={slide.heading || ""} />}
      {slide?.video && (
        <Programme key={`${slide.video}-${playback?.run}`} slide={slide} playback={playback} loop={Boolean(slide.loop || loopVideo)}
                   sound={sound} onEnded={onEnded} onMuted={onMuted} />
      )}
      {slide && hasText && (
        <div ref={box} className="slide" key={JSON.stringify([slide.at, slide.label, slide.verses, slide.text, slide.heading])}>
          {slide.heading && <h2>{slide.heading}</h2>}
          {slide.verses && (
            <p>
              {slide.verses.map((v, i) => (
                <span key={i}>{theme.numbers && slide.verses!.length > 1 && <sup>{v.verse}</sup>}{v.text} </span>
              ))}
            </p>
          )}
          {slide.text && <p>{slide.text}</p>}
          {slide.footer && <footer>{slide.footer}</footer>}
        </div>
      )}
    </div>
  );
}

function Programme({ slide, playback, loop, sound, onEnded, onMuted }: {
  slide: Slide; loop: boolean; playback?: Playback; sound?: boolean; onEnded?: (run: number) => void; onMuted?: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const paused = playback ? playback.paused : true; // outside Live (a preview), it stays on the first frame
  useEffect(() => {
    const player = video.current!;
    if (paused) { player.pause(); return; }
    player.play().catch((error: DOMException) => {
      if (error.name !== "NotAllowedError" || player.muted) return;
      player.muted = true; // the browser wants a click on this window before it allows sound
      player.play().catch(() => {});
      onMuted?.();
    });
  }, [paused]);
  return (
    <video ref={video} className="picture programme" src={`/media/videos/${slide.video}`} muted={!sound} loop={loop} playsInline
           preload="auto" onEnded={() => playback && onEnded?.(playback.run)} />
  );
}
