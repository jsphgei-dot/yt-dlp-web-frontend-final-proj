# Each Item downloads in its own subprocess

yt-dlp's download call blocks, and it offers no cancel method. The only supported way to abort is to raise DownloadCancelled from inside a progress callback, which cannot interrupt a download stalled in a network read and cannot recover a wedged extractor at all. So each Item runs in its own process, with progress sent back to the server over an interprocess queue, and cancellation implemented as terminating that process.

## Consequences

Cancel becomes immediate and unconditional rather than cooperative, and a crash inside yt-dlp cannot take the API down with it. The costs are that progress is no longer a direct function call, partial files left behind by a killed process have to be cleaned up by the parent, and worker count becomes a real resource decision rather than an arbitrary number.
