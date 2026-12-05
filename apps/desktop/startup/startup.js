const status = document.getElementById('status');
const actions = document.getElementById('actions');
const retry = document.getElementById('retry');
const dataFolder = document.getElementById('open-data');

window.electronAPI.startupStatus().then(({ phase, message }) => {
  status.textContent = message;
  actions.hidden = phase !== 'failed';
  if (!actions.hidden) retry.focus();
}).catch(() => {
  status.textContent = 'Could not read startup status. Close and reopen Vision Studio.';
});

retry.addEventListener('click', async () => {
  actions.hidden = true;
  status.textContent = 'Starting the local backend…';
  try {
    await window.electronAPI.retryStartup();
  } catch {
    status.textContent = 'Could not retry startup. Close and reopen Vision Studio.';
  }
});

dataFolder.addEventListener('click', async () => {
  try {
    const error = await window.electronAPI.openDataFolder();
    if (error) status.textContent = 'Could not open the application data folder.';
  } catch {
    status.textContent = 'Could not open the application data folder.';
  }
});
