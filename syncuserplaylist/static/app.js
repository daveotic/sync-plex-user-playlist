const get = id => document.getElementById(id);
const titles = {users: 'Accounts', playlists: 'Playlists'};
const options = {users: [], playlists: []};
let schedule, scheduleDirty = false;
let groups = [], current, saved, dirty = false, busy = true, saving = false;

function validation() {
  for (const group of groups) {
    if (!group.name.trim()) return 'Enter a group name.';
    const minimum = group.include_admin ? 1 : 2;
    if (group.users.length < minimum || !group.playlists.length) {
      return group.name + ' needs at least ' + minimum + ' shared account' +
        (minimum === 1 ? '' : 's') + ' and one playlist.';
    }
  }
  return '';
}

function controls() {
  get('run').disabled = !saved || !schedule || scheduleDirty || busy || dirty || saving || !groups.length;
  get('save').disabled = !dirty || saving || !!validation();
  get('discard').disabled = !dirty || saving;
}

function showGroups() {
  get('groups').replaceChildren(...groups.map(group => {
    const button = element('button', group.name || 'Untitled');
    const count = group.users.length + Number(group.include_admin);
    const suffix = group.playlists.length === 1 ? ' playlist' : ' playlists';
    button.append(element('small', count + ' accounts · ' + group.playlists.length + suffix));
    button.setAttribute('aria-current', String(current === group));
    button.onclick = () => openGroup(group);
    return button;
  }));
}

function change() {
  dirty = true;
  get('feedback').textContent = validation() || (groups.length ? 'Unsaved changes' :
    'Saving will stop all playlist syncing.');
  showGroups();
  controls();
}

function openGroup(group) {
  current = group;
  showGroups();
  get('editor').hidden = !group;
  get('empty').hidden = !!group;
  if (!group) return;
  get('name').value = group.name;
  get('admin').checked = group.include_admin;
  render();
}

function restore(data) {
  const index = groups.indexOf(current);
  saved = data;
  groups = structuredClone(data.groups);
  dirty = false;
  get('workspace').hidden = false;
  openGroup(groups[index] || groups[0]);
  get('feedback').textContent = validation() ?
    'Empty environment lists mean all. Choose explicit accounts and playlists before saving groups.' : '';
  controls();
}

get('name').oninput = event => {
  current.name = event.target.value;
  change();
};
get('admin').onchange = event => {
  current.include_admin = event.target.checked;
  change();
};
get('new').onclick = () => {
  const group = {name:'', include_admin:saved.default_include_admin, users:[], playlists:[], cover_playlists:[]};
  groups.push(group);
  openGroup(group);
  change();
  get('name').focus();
};
get('remove').onclick = () => {
  if (!confirm('Remove “' + (current.name || 'Untitled') + '” from sync? Your Plex playlists will stay intact.')) return;
  const index = groups.indexOf(current);
  groups.splice(index, 1);
  openGroup(groups[index] || groups.at(-1));
  change();
};
get('discard').onclick = () => restore(saved);
window.addEventListener('beforeunload', event => {
  if (dirty || scheduleDirty) {
    event.preventDefault();
    event.returnValue = '';
  }
});
async function api(path, data) {
  const response = await fetch('/api/' + path, data && {
    method: 'POST', headers: {'X-Panel':'1', 'Content-Type':'application/json'},
    body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) throw Error(result.error || 'Request failed');
  return result;
}

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function picker(key) {
  const selected = new Set(current[key]);
  const box = element('article', '');
  const heading = element('h3', '');
  const form = element('form', '');
  const field = document.createElement('input');
  field.type = 'text';
  field.placeholder = key === 'users' ? 'Exact Plex username' : 'Exact playlist title';
  field.setAttribute('aria-label', field.placeholder);
  const list = element('div', '');
  list.className = 'list';
  function count() {
    heading.textContent = titles[key] + ' · ' + selected.size + ' selected';
  }
  count();
  form.append(field, element('button', 'Add'));
  form.onsubmit = event => {
    event.preventDefault();
    if (!field.value.trim()) return;
    selected.add(field.value.trim());
    current[key] = [...selected];
    change();
    render();
  };
  for (const name of new Set([...selected, ...options[key]])) {
    const label = element('label', '');
    const check = document.createElement('input');
    check.type = 'checkbox';
    check.checked = selected.has(name);
    label.append(check, name);
    let cover;
    if (key === 'playlists') {
      const row = element('div', '');
      row.className = 'playlist-row';
      const art = element('label', '');
      cover = document.createElement('input');
      cover.type = 'checkbox';
      cover.setAttribute('aria-label', 'Sync cover art for ' + name);
      cover.disabled = !check.checked;
      cover.checked = current.cover_playlists.includes(name);
      cover.onchange = () => {
        if (cover.checked) current.cover_playlists.push(name);
        else current.cover_playlists = current.cover_playlists.filter(title => title !== name);
        change();
      };
      art.append(cover, 'Sync cover');
      row.append(label, art);
      list.append(row);
    } else {
      list.append(label);
    }
    check.onchange = () => {
      if (check.checked) selected.add(name);
      else selected.delete(name);
      if (cover) {
        cover.disabled = !check.checked;
        if (!check.checked) {
          cover.checked = false;
          current.cover_playlists = current.cover_playlists.filter(title => title !== name);
        }
      }
      current[key] = [...selected];
      count();
      change();
    };
  }
  box.append(heading, element('p', key === 'users' ? 'Choose two or more participants. The admin counts when included.' :
    'Tracks and summaries sync for selected playlists. Cover art is optional.'), form, list);
  return box;
}

function render() {
  if (!current) return;
  get('choices').replaceChildren(...Object.keys(titles).map(picker));
}

async function load() {
  get('refresh').disabled = true;
  try {
    if (!saved) restore(await api('groups'));
    get('admin-name').textContent = '';
    get('notice').textContent = 'Loading Plex lists…';
    const catalog = await api('catalog');
    Object.assign(options, catalog);
    get('admin-name').textContent = catalog.owner;
    get('owner').textContent = 'Plex · ' + catalog.owner;
    get('notice').textContent = catalog.failed.length ?
      'Could not load playlists for ' + catalog.failed.join(', ') + '. Add missing titles by name.' : '';
    render();
  } catch (e) {
    get('notice').textContent = e.message;
  } finally {
    get('refresh').disabled = false;
  }
}

let lastComparison = '';
async function chooseCover(conflict, image) {
  const feedback = get('cover-feedback');
  get('comparisons').inert = true;
  try {
    await api('covers', {id:conflict.id, image});
    feedback.textContent = conflict.title + (image ? ' · Saved for the next live run' : ' · Choice cleared');
    await refresh();
  } catch (e) { feedback.textContent = e.message; }
  finally { get('comparisons').inert = false; }
}

function showCovers(status) {
  get('comparisons').inert = status.state === 'running';
  if (status.state === 'running') return;
  const conflicts = status.conflicts || [];
  const signature = JSON.stringify(conflicts);
  if (lastComparison === signature) return;
  lastComparison = signature;
  get('covers').hidden = !conflicts.length;
  get('cover-count').textContent = 'Review playlist covers · ' + conflicts.length;
  const cards = conflicts.map(conflict => {
    const card = element('article', '');
    card.append(element('p', conflict.group), element('h3', conflict.title));
    const options = element('div', '');
    options.className = 'cover-options';
    for (const {user, image} of conflict.options) {
      const selected = image && conflict.selected === image;
      const button = element('button', '');
      button.disabled = true;
      button.setAttribute('aria-pressed', String(!!selected));
      if (image) {
        const img = document.createElement('img');
        img.alt = user + ' playlist cover';
        img.loading = 'lazy';
        img.onload = () => { button.disabled = false; };
        img.src = '/api/covers/' + image;
        button.append(img);
        button.onclick = () => chooseCover(conflict, selected ? null : image);
      }
      button.append(element('strong', user), element('span', !image ? 'No custom cover' :
        selected ? '✓ Selected · Undo' : 'Use this cover'));
      options.append(button);
    }
    card.append(options);
    return card;
  });
  get('comparisons').replaceChildren(...cards);
}

async function refresh() {
  try {
    const s = await api('status');
    busy = s.queued || s.state === 'running';
    const labels = {running:'Syncing…', idle:'No runs yet', success:'Sync complete',
      warning:'Completed with warnings', error:'Sync failed'};
    get('state').textContent = (s.test ? 'Preview · ' : 'Live · ') + (s.queued ? 'Sync queued' : labels[s.state]);
    get('time').textContent = s.started_at ? 'Started ' + new Date(s.started_at).toLocaleString() : 'Last run';
    showCovers(s);
    get('issues').replaceChildren();
    for (const key of ['errors','warnings']) {
      for (const message of s[key] || []) {
        if (message.includes('Choose a cover for ')) continue;
        const issue = element('p', (key === 'errors' ? 'Error · ' : 'Warning · ') + message);
        issue.className = key.slice(0,-1);
        get('issues').append(issue);
      }
    }
  } catch (e) {
    busy = true;
    get('state').textContent = 'Status unavailable';
  }
  controls();
}

get('save').onclick = async () => {
  saving = true;
  get('workspace').inert = true;
  controls();
  try {
    restore(await api('groups', {groups}));
    await refresh();
    get('feedback').textContent = groups.length ? 'Saved for the next run' : 'Playlist syncing stopped';
  } catch (e) { get('feedback').textContent = e.message; }
  get('workspace').inert = false;
  saving = false;
  controls();
};
get('run').onclick = async () => {
  busy = true;
  controls();
  try { await api('run', {}); }
  catch (e) { get('feedback').textContent = e.message; }
  await refresh();
};
function showSchedule(data) {
  schedule = data;
  scheduleDirty = false;
  const {overrides, defaults} = data;
  get('default-mode').textContent = 'Environment · ' + (defaults.test ? 'Preview' : 'Live');
  get('mode').value = overrides.test === null ? '' : overrides.test ? 'test' : 'live';
  get('interval').placeholder = 'Environment · ' + defaults.interval;
  get('interval').value = overrides.interval ?? '';
  get('effective').textContent = (data.test ? 'Preview' : 'Live') + ' · ' +
    (data.interval ? data.interval + 's between runs' : 'Continuous');
  get('apply').disabled = true;
  controls();
}

get('runtime').oninput = () => {
  scheduleDirty = true;
  get('apply').disabled = !schedule;
  get('run-feedback').textContent = 'Unsaved run settings';
  controls();
};
get('runtime').onsubmit = async event => {
  event.preventDefault();
  if (!schedule || !scheduleDirty) return;
  const mode = get('mode').value;
  const test = mode ? mode === 'test' : null;
  const interval = get('interval').value === '' ? null : get('interval').valueAsNumber;
  if (schedule.test && !(test ?? schedule.defaults.test) &&
      !confirm('Enable live writes for all saved groups starting with the next run?')) return;
  get('runtime').inert = true;
  try {
    showSchedule(await api('runtime', {test, interval}));
    get('run-feedback').textContent = 'Saved. The current run keeps its original mode.';
  } catch (e) { get('run-feedback').textContent = e.message; }
  finally { get('runtime').inert = false; }
};
api('runtime').then(showSchedule).catch(e => { get('effective').textContent = e.message; });
get('refresh').onclick = load;
load();
refresh();
setInterval(refresh, 3000);
