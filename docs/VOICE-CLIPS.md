# Make the Bua clips by hand

The three texts are in `data/demo/voice/2026-12-23/`: `bua-1.txt`, `bua-2.txt`, `bua-3.txt` (3,182 characters in all). Nothing here is sent automatically.

1. Log in at elevenlabs.io and open Text to Speech.
2. Set: voice **Bua - Warm Conversational Thai Female**, model **Eleven v4**, language **Thai**, stability about 0.50, similarity about 0.75, clone strength lowest.
3. Paste all of `bua-1.txt`. Do not change the text or add tags such as [laughs]. Generate, listen, then download as MP3.
4. Do the same for `bua-2.txt` and `bua-3.txt` with the same settings.
5. Name the files `bua-1.mp3`, `bua-2.mp3`, `bua-3.mp3` and put them in the same folder as the texts.

Listen for: เอสเอ็มเอช, เคแอลเอ, บาร์เคลย์ส, เอ็นวิเดีย, แนสแด็ก, and the numbers.

To write the texts again: `RW_DATA_DIR=data/demo uv run rw --date 2026-12-23 voice --export`. If the approved page changes, the clips must be made again.

The free plan is non-commercial and needs "elevenlabs.io" in the title of anything published. Every frame of the voiced video says "Voice: elevenlabs.io".

Then build the video: `RW_DATA_DIR=data/demo uv run rw --date 2026-12-23 video --voice clips`. Captions are matched to the pauses in the voice. A missing clip, or one older than its text, is refused.
