"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "@/components/ThemeProvider";
import type { ThemePreference } from "@/lib/theme";
import Section from "./Section";

const OPTIONS: { value: ThemePreference; label: string; Icon: typeof Sun }[] = [
  { value: "system", label: "System", Icon: Monitor },
  { value: "dark", label: "Dark", Icon: Moon },
  { value: "light", label: "Light", Icon: Sun },
];

export default function AppearanceSection() {
  const { preference, setPreference } = useTheme();
  return (
    <Section id="appearance" title="Appearance" description="System follows your device's light or dark setting.">
      <fieldset>
        <legend className="sr-only">Theme</legend>
        <div className="flex flex-wrap gap-2.5">
          {OPTIONS.map(({ value, label, Icon }) => (
            <label
              key={value}
              className="flex h-10 min-w-28 cursor-pointer items-center justify-center gap-2 rounded-lg border border-border px-4 text-sm has-[:checked]:border-brand has-[:checked]:bg-accent-soft has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[var(--accent)]"
            >
              <input type="radio" name="theme" value={value} checked={preference === value} onChange={() => setPreference(value)} className="sr-only" />
              <Icon className="size-4" aria-hidden /> {label}
            </label>
          ))}
        </div>
      </fieldset>
    </Section>
  );
}
