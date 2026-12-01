# Web Yt-dlp

A self hosted web UI for yt-dlp, run by a single user behind a private network such as Tailscale. It downloads video and audio, and gives the user control over what metadata gets written into the resulting files.

## Language

### Work

**Source Link**:
A single URL the user pastes in. It may point at one video, a playlist, or a channel.
_Avoid_: URL, video link, input

**Batch**:
Everything one Source Link expands into, treated as a single unit of user intent. A Batch carries exactly one Argument Vector and one Metadata Profile.
_Avoid_: job, task, group

**Item**:
One downloadable video or track inside a Batch. The smallest thing that can succeed or fail on its own.
_Avoid_: video, entry, download

**Probe**:
A metadata only inspection of a Source Link, run before anything is queued. It is what produces the Items of a Batch and the preview the user edits against.
_Avoid_: dry run, scan, fetch

**Stage**:
Which part of processing an Item is currently in, such as fetching video, fetching audio, merging, or writing tags. An Item passes through several Stages and progress restarts within each one.
_Avoid_: step, phase, status

**Queue**:
The ordered set of Items waiting to be processed, plus the Items currently being processed.
_Avoid_: backlog, pipeline

**History Entry**:
The durable record of an Item that reached a terminal state, whether it completed or failed.
_Avoid_: log, archive, record

### Configuration

**Argument Vector**:
The full list of yt-dlp arguments that a Batch will run under. It is the canonical form of a Batch's configuration, and every control in the UI is a view over it.
_Avoid_: options, settings, flags, config

**Curated Control**:
A purpose built UI control that reads and writes one part of the Argument Vector, such as a format picker or an audio codec dropdown.
_Avoid_: widget, field, setting

**Advanced Arguments**:
Arguments the user typed directly that no Curated Control covers. They live in the same Argument Vector and are shown alongside the curated ones.
_Avoid_: raw args, extra flags, passthrough

**Metadata Profile**:
The set of Field Rules attached to a Batch. It is composed once per Batch and resolved separately for every Item, so it is never edited per Item.
_Avoid_: tags, metadata, tag set

**Field Rule**:
An instruction for how one metadata field gets its value. A field is either left to yt-dlp's own extraction, set to a literal the user typed, or derived from another field.
_Avoid_: mapping, tag rule, override

### Destination

**Download Root**:
The one directory on the host that the application is permitted to write into. It is fixed at deploy time and cannot be changed from the UI.
_Avoid_: base path, output dir

**Destination**:
The folder inside the Download Root that a Batch's files land in.
_Avoid_: path, folder, output
