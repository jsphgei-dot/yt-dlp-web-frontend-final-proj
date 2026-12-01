# The yt-dlp argument vector is the canonical job configuration

Rather than defining our own options schema and translating it into yt-dlp arguments at download time, a Batch stores the yt-dlp argument vector itself, and every Curated Control in the UI is a two way view over that vector. Arguments the user pastes in that no control covers stay in the vector and are displayed next to the curated ones, so the UI never silently drops or reorders what the user asked for. Metadata is expressed the same way, using yt-dlp's own field rule syntax instead of an invented one, which means anything yt-dlp can do is reachable without us modelling it first.

## Consequences

Round tripping is the hard part: the UI has to parse an arbitrary argument vector back into control state, and a control that cannot represent what it parsed has to degrade visibly rather than overwrite it. In exchange, yt-dlp gaining a new feature costs us nothing, and the application's behaviour is always explainable as a command line a user could have run themselves.
