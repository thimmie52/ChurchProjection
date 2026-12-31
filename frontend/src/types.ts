// The messages and records exchanged with the Python server (live.py and library.py).

export type Kind = "scripture" | "song" | "deck" | "video";
export type Position = "full" | "upper" | "lower";

export interface Slide {
  at: number;
  label: string;
  footer: string;
  verses?: { verse: number; text: string }[]; // scripture
  text?: string; // songs and slides
  heading?: string; // slides
  image?: string; // slides
  video?: string; // videos
  loop?: boolean;
}

export interface Summary { key: string; kind: Kind; title: string; text: string; quoted?: boolean }
export interface Item extends Summary { slides: Slide[]; index: number }

export interface Theme {
  id: string;
  title: string;
  background: string;
  ink: string;
  accent: string;
  strip: string;
  transparent: boolean;
  media: string;
  dim: number;
  font: "serif" | "georgia" | "sans" | "rounded" | "condensed";
  size: number;
  align: "left" | "center" | "right";
  bold: boolean;
  uppercase: boolean;
  shadow: boolean;
  numbers: boolean;
}

export interface Song { id: string; title: string; author: string; text: string }
export interface Deck { id: string; title: string; slides: { title: string; body: string; image: string }[] }
export interface Video { id: string; title: string; file: string; loop: boolean }
export interface Library { songs: Song[]; decks: Deck[]; videos: Video[]; themes: Theme[] }

export interface Playback { run: number; paused: boolean }

export interface Desk {
  preview: Item | null;
  live: Item | null;
  last_kind: Kind;
  queue: Summary[];
  detections: Summary[];
  mode: "manual" | "auto";
  looks: Record<Kind, { theme: string; position: Position }>;
  loop: { on: boolean; seconds: number; scope: "item" | "queue" };
  playback: Playback;
  whisper: { state: "off" | "loading" | "on"; error: string };
  displays: number;
  backgrounds: string[];
}

export interface DisplayState {
  slide: Slide | null;
  theme: Omit<Theme, "id">;
  position: Position;
  playback: Playback;
  loop_video: boolean;
}

export const isVideo = (file: string) => /\.(mp4|webm)$/.test(file);
