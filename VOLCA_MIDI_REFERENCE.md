# Volca MIDI Channel Quick Reference

A troubleshooting companion for this MIDI host. The OLED's top-right numeral
shows the **last channel** the host saw a note on — bang one nanoPAD2 pad
repeatedly and read the number. Then check it against the table below for the
Volca you're trying to reach.

> The #1 cause of "connected but silent" is a channel mismatch: the route is
> live (and the channel numeral updates), but the Volca ignores the notes
> because they're on the wrong channel or use the wrong note numbers. None of
> these Volcas use OMNI mode, so a mismatch is totally silent with no clue.

## Defaults and how to change the channel

| Unit | Default RX channel | Enter channel-set mode | Pick channel | Save |
|------|--------------------|------------------------|--------------|------|
| **Volca Beats** | **10** | Hold **MEMORY** while powering on | Step buttons 1–16 = ch 1–16 | press **REC** |
| **Volca Sample2** | **Multi** (Parts 1–10 = ch 1–10) | Hold **FUNC** while powering on, press **step 10** | **SAMPLE** encoder: `Mult` or `CH.01`–`CH.16` | press **REC** |
| **Volca Bass** | **1** | Hold **MEMORY** while powering on | Keyboard keys 1–16 = ch 1–16 | press **REC** |

## Note maps

**Volca Beats** — all drum parts on the one channel, triggered by fixed notes.
Out-of-range notes make no sound at all.

| Note | Drum | Note | Drum |
|------|------|------|------|
| 36 | Kick | 46 | Open hat |
| 38 | Snare | 39 | Clap |
| 43 | Lo tom | 75 | Claves* |
| 50 | Hi tom | 67 | Agogo* |
| 42 | Closed hat | 49 | Crash* |

\* Claves/Agogo/Crash note numbers are community-reported, not in Korg's
official 7-note chart. Verify by ear.

**Volca Sample2**
- **Multi mode (default):** each sample part listens on its own channel,
  Part 1 → ch 1 … Part 10 → ch 10. Route different pads to different channels
  to hit different slots. Received note range 36–84.
- **Single mode (`CH.01`–`CH.16`):** all parts on one channel; notes **48–57**
  trigger Parts 1–10. Switching to `Mult` again is fully reversible.
- Note: Sample2 does not play samples chromatically by pitch from note-on by
  default — a note just triggers the part at its preset pitch.

**Volca Bass** — monophonic chromatic synth, receives the full note range
(0–127), last-note priority. All three oscillators sound from one note on the
one channel. Useful CCs include 40 Octave, 41 LFO Rate, 42 LFO Int, 43–45 VCO
pitch, 46 Attack, 47 Decay/Release, 48 Cutoff EG Int, 49 Gate Time.

## Two silent-failure traps beyond channel mismatch

1. **"MIDI RX ShortMessage" must be ON** (Beats and Bass). If OFF, transport
   (start/stop) still works but **notes never sound**. Set it via the *other*
   power-on menu: hold **FUNC** at power-on, then step button 7 toggles it.
   This is a separate menu from the MEMORY-at-power-on channel menu — don't
   confuse the two.
2. **Wrong note numbers** (Beats and Sample2). These only respond to specific
   notes; anything else is silently ignored. The Bass, by contrast, takes the
   whole range.

## Suggested channel plan for this rig

A clean, non-overlapping starting point:

- **Volca Beats → channel 10** (its default; pads send notes 36/38/42/46/39…)
- **Volca Bass → channel 1** (its default; pads send chromatic notes)
- **Volca Sample2 → Multi mode**, reach slots on channels 1–10 — but note this
  *overlaps* Bass (ch 1) and Beats (ch 10). If you want them fully independent,
  switch Sample2 to **single mode on a free channel** (e.g. `CH.05`) and send
  notes 48–57, or move Bass/Beats off 1/10.

Set each channel deliberately rather than trusting factory defaults — a prior
owner or firmware reset may have changed them. Use the OLED channel numeral
plus a single repeated pad to confirm what each unit actually answers to.
