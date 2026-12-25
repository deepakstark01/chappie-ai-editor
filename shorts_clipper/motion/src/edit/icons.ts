// The icons the planner may ask for (keys = names in video_edit.py ICONS). Lucide, ISC licence.
import * as L from "lucide-react";
import type { LucideIcon } from "lucide-react";
const all = L as unknown as Record<string, LucideIcon>;
const pascal = (s: string) => s.split("-").map((p) => p[0].toUpperCase() + p.slice(1)).join("");
export const icon = (name: string): LucideIcon => all[pascal(name)] ?? L.Sparkles;
