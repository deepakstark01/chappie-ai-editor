import React from "react";
import { icons } from "lucide-react";

/** Signs of the places people talk about, in their own colours. */
export const BRANDS: Record<string, { name: string; bg: string; ink: string; path?: string; icon?: keyof typeof icons }> = {
  youtube: { name: "YouTube", bg: "#FF0033", ink: "#fff" },
  instagram: { name: "Instagram", bg: "radial-gradient(circle at 28% 108%, #FFDC7D 0%, #FCAF45 14%, #F56040 34%, #E1306C 56%, #C13584 70%, #833AB4 86%, #5851DB 100%)", ink: "#fff" },
  discord: { name: "Discord", bg: "#5865F2", ink: "#fff", path: "M20.3 4.4A19.8 19.8 0 0 0 15.4 3l-.6 1.3a18.4 18.4 0 0 0-5.6 0L8.6 3a19.7 19.7 0 0 0-4.9 1.5C.6 9.1-.3 13.7.1 18.2a19.9 19.9 0 0 0 6 3l1.3-2.1a13 13 0 0 1-2-1l.5-.4a14.2 14.2 0 0 0 12.2 0l.5.4c-.6.4-1.3.7-2 1l1.3 2.1a19.8 19.8 0 0 0 6-3c.5-5.2-.8-9.7-3.6-13.8ZM8 15.4c-1.2 0-2.2-1.1-2.2-2.4S6.8 10.6 8 10.6s2.2 1.1 2.2 2.4-1 2.4-2.2 2.4Zm8 0c-1.2 0-2.2-1.1-2.2-2.4s1-2.4 2.2-2.4 2.2 1.1 2.2 2.4-1 2.4-2.2 2.4Z" },
  facebook: { name: "Facebook", bg: "#1877F2", ink: "#fff", path: "M13.5 22v-8.2h2.8l.4-3.2h-3.2V8.5c0-.9.3-1.6 1.6-1.6h1.7V4.1c-.3 0-1.3-.1-2.5-.1-2.5 0-4.1 1.5-4.1 4.2v2.4H7.4v3.2h2.8V22z" },
  twitch: { name: "Twitch", bg: "#9146FF", ink: "#fff", path: "M4.3 2 3 5.4v13.9h4.8V22h2.7l2.6-2.7h3.9L22.2 14V2H4.3zm16 11.1-3 3.1h-4.8L9.9 18.8v-2.6H5.8V3.9h14.5v9.2zM17.3 7v5.2h-1.8V7h1.8zm-4.8 0v5.2h-1.8V7h1.8z" },
  x: { name: "X", bg: "#0b0b0e", ink: "#fff", path: "M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" },
  whatsapp: { name: "WhatsApp", bg: "#25D366", ink: "#fff", icon: "Phone" },
  telegram: { name: "Telegram", bg: "#26A5E4", ink: "#fff", icon: "Send" },
  tiktok: { name: "TikTok", bg: "#0b0b0e", ink: "#fff", icon: "AudioLines" },
  like: { name: "Like", bg: "#2F7BFF", ink: "#fff", icon: "ThumbsUp" },
  share: { name: "Share", bg: "#00B894", ink: "#fff", icon: "Share2" },
  subscribe: { name: "Subscribe", bg: "#FF0033", ink: "#fff", icon: "Bell" },
  clip: { name: "Clips", bg: "linear-gradient(150deg, #fff, #FFD60A 46%)", ink: "#0b0b0e", icon: "Clapperboard" },
};

export const Brand: React.FC<{ id: string; size: number }> = ({ id, size }) => {
  const b = BRANDS[id] ?? BRANDS.clip, Icon = b.icon ? icons[b.icon] : undefined, s = size * 0.6;
  return (
    <div style={{ width: size, height: size, borderRadius: size * 0.27, background: b.bg, display: "flex", alignItems: "center", justifyContent: "center", boxShadow: "inset 0 2px 0 rgba(255,255,255,.35), 0 18px 44px rgba(0,0,0,.5)" }}>
      {id === "youtube" && <svg width={size * 0.66} height={size * 0.66} viewBox="0 0 24 24"><rect x="1" y="4.6" width="22" height="14.8" rx="4.4" fill="#fff" /><path d="M9.8 8.4v7.2l6.1-3.6z" fill="#FF0033" /></svg>}
      {id === "instagram" && <svg width={s} height={s} viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth={2.1}><rect x="2.2" y="2.2" width="19.6" height="19.6" rx="5.8" /><circle cx="12" cy="12" r="4.6" /><circle cx="17.7" cy="6.3" r="1.35" fill="#fff" stroke="none" /></svg>}
      {b.path && <svg width={s} height={s} viewBox="0 0 24 24" fill={b.ink}><path d={b.path} /></svg>}
      {Icon && <Icon size={s} strokeWidth={2.2} color={b.ink} />}
    </div>
  );
};
