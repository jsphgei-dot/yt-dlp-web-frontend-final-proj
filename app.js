const downloadForm = document.querySelector('#download');
const audioOptionsSection = document.querySelector('#audio-only');
const errorMessage = document.querySelector('#error');
const queueListElement = document.querySelector('#queue');
const historyListElement = document.querySelector('#history');

downloadForm.addEventListener('change', () => {
  audioOptionsSection.hidden = downloadForm.elements.type.value !== 'audio';
});

downloadForm.addEventListener('submit', async (submitEvent) => {
  submitEvent.preventDefault();
  errorMessage.textContent = '';

  const downloadOptions = Object.fromEntries(new FormData(downloadForm));
  downloadOptions.brackets = downloadForm.elements.brackets.checked;

  const downloadResponse = await fetch('/api/download', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(downloadOptions),
  });
  if (!downloadResponse.ok) {
    const errorResponseBody = await downloadResponse.json();
    errorMessage.textContent = errorResponseBody.detail;
    return;
  }
  downloadForm.elements.url.value = '';
  refresh();
});

async function refresh() {
  const [queueResponse, historyResponse] = await Promise.all([fetch('/api/queue'), fetch('/api/history')]);
  const queuedJobs = await queueResponse.json();
  const historyEntries = await historyResponse.json();

  queueListElement.innerHTML = '';
  if (queuedJobs.length === 0) {
    const emptyQueueListItem = document.createElement('li');
    emptyQueueListItem.textContent = 'Nothing is downloading.';
    queueListElement.append(emptyQueueListItem);
  }
  for (const queuedJob of queuedJobs) {
    const queueListItem = document.createElement('li');

    const jobTitleText = document.createElement('span');
    jobTitleText.textContent = queuedJob.title;

    const jobStageText = document.createElement('span');
    jobStageText.textContent = `${queuedJob.stage} · ${queuedJob.percent}%`;

    const cancelButton = document.createElement('button');
    cancelButton.type = 'button';
    cancelButton.textContent = 'Cancel';
    cancelButton.setAttribute('aria-label', `Cancel ${queuedJob.title}`);
    cancelButton.addEventListener('click', async () => {
      await fetch(`/api/cancel/${queuedJob.id}`, { method: 'POST' });
      refresh();
    });

    const jobProgressBar = document.createElement('progress');
    jobProgressBar.max = 100;
    jobProgressBar.value = queuedJob.percent;
    jobProgressBar.setAttribute('aria-label', queuedJob.title);

    queueListItem.append(jobTitleText, jobStageText, cancelButton, jobProgressBar);
    queueListElement.append(queueListItem);
  }

  historyListElement.innerHTML = '';
  for (const historyEntry of historyEntries) {
    const historyListItem = document.createElement('li');

    const entryTitleText = document.createElement('span');
    entryTitleText.textContent = historyEntry.title;

    const entrySummaryText = document.createElement('span');
    const downloadTypeLabel = historyEntry.type === 'audio' ? 'Audio' : 'Video';
    const downloadStatusLabel = historyEntry.status === 'failed' ? 'Failed' : 'Completed';
    const finishedAtLabel = new Date(historyEntry.finished_at).toLocaleString();
    entrySummaryText.textContent = `${downloadTypeLabel} · ${downloadStatusLabel} · ${finishedAtLabel}`;

    const savedPathOrErrorText = document.createElement('span');
    savedPathOrErrorText.textContent = historyEntry.detail;

    historyListItem.append(entryTitleText, entrySummaryText, savedPathOrErrorText);
    historyListElement.append(historyListItem);
  }
}

const sharedLinkFromAddressBar = new URLSearchParams(window.location.search).get('url');
if (sharedLinkFromAddressBar) {
  downloadForm.elements.url.value = sharedLinkFromAddressBar;
  window.history.replaceState(null, '', '/');
}

refresh();
setInterval(refresh, 1000);
