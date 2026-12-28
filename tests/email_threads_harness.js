/**
 * Runs the email_threads Apps Script under Node, against stand-ins for
 * Gmail, the Admin SDK, the Sheets API, and the script's
 * properties (tests/test_email_threads.py).
 *
 * Reads JSON on stdin: { mailbox: [{ id, raw (base64url), payload (as
 * Gmail's "full" format gives it), attachments ({ id: base64url }), labels,
 * new }], groups: { address: [member addresses] } (the Workspace's),
 * sendAs: [addresses], props: {}, sheets: { tab: rows }, now (ISO),
 * run: [function names] }.
 * Messages marked new are the ones Gmail's history lists as just added;
 * those marked unspammed, as just taken out of Spam; those marked read, as
 * just losing another label.
 * labels (made by earlier runs) and historyExpired are optional.
 * Writes { sent: [{ id, raw }], mailbox, props, sheets, labels, logs, errors }.
 */
const vm = require('vm'), fs = require('fs'), path = require('path');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const dir = path.join(__dirname, '..', 'email_threads');

const mailbox = input.mailbox || [];
const groups = input.groups || {};
const props = Object.assign({}, input.props);
const sheets = input.sheets || null;
const sent = [], logs = [], errors = [];
const labels = [{ id: 'INBOX', name: 'INBOX' }, { id: 'SENT', name: 'SENT' }].concat(input.labels || []);
let nextId = 0x1000;
const FakeDate = class extends Date {
  constructor(...args) { if (args.length) super(...args); else super(input.now || Date.now()); }
  static now() { return input.now ? new Date(input.now).getTime() : Date.now(); }
};

function headersOf(raw) {
  const text = Buffer.from(raw, 'base64url').toString('latin1');
  const end = text.search(/\r?\n\r?\n/);
  const out = [];
  for (const line of text.slice(0, end < 0 ? text.length : end).split(/\r?\n/)) {
    if (/^[ \t]/.test(line) && out.length) { out[out.length - 1].value += ' ' + line.trim(); continue; }
    const i = line.indexOf(':');
    if (i > 0) out.push({ name: line.slice(0, i), value: line.slice(i + 1).trim() });
  }
  return out;
}

function find(id) {
  const m = mailbox.find(x => x.id === id);
  if (!m) throw new Error(`No message ${id}`);
  return m;
}

const Gmail = {
  Users: {
    getProfile: () => ({ historyId: '500' }),
    History: {
      list: (user, opts) => {
        if (input.historyExpired) throw new Error('Requested entity was not found.');
        const types = opts.historyTypes;
        const removed = (key, label) => (types.includes('labelRemoved') ? mailbox.filter(m => m[key])
          .map(m => ({ labelsRemoved: [{ message: { id: m.id }, labelIds: [label] }] })) : []);
        return {
          history: [...mailbox.filter(m => m.new)
            .map(m => ({ messagesAdded: [{ message: { id: m.id } }] })),
          ...removed('unspammed', 'SPAM'), ...removed('read', 'UNREAD')],
          historyId: '600',
        };
      },
    },
    Labels: {
      list: () => ({ labels }),
      create: (label) => { const made = { id: `Label_${labels.length - 1}`, name: label.name }; labels.push(made); return made; },
    },
    Messages: {
      get: (user, id, opts) => {
        const m = find(id);
        if (opts.format === 'raw') return { id, raw: m.raw, labelIds: m.labels };
        if (opts.format === 'full') return { id, labelIds: m.labels, payload: m.payload };
        const wanted = (opts.metadataHeaders || []).map(h => h.toLowerCase());
        return { id, labelIds: m.labels, payload: { headers: headersOf(m.raw)
          .filter(h => wanted.includes(h.name.toLowerCase())) } };
      },
      Attachments: {
        get: (user, id, attachmentId) => ({ data: find(id).attachments[attachmentId] }),
      },
      list: (user, opts) => ({ messages: mailbox.filter(m => !(m.labels || []).includes('Label_1') &&
        (opts.includeSpamTrash || !(m.labels || []).includes('SPAM')))
        .map(m => ({ id: m.id })) }),
      modify: (change, user, id) => {
        const m = find(id);
        m.labels = (m.labels || []).filter(l => !(change.removeLabelIds || []).includes(l))
          .concat(change.addLabelIds || []);
      },
      send: (resource) => {
        const id = (nextId++).toString(16);
        // Gmail delivers by To, Cc, and Bcc, and keeps Bcc out of what it stores.
        sent.push({ id, raw: resource.raw });
        mailbox.push({ id, raw: resource.raw, labels: ['SENT'], payload: { mimeType: 'text/plain' } });
        return { id };
      },
    },
    Settings: { SendAs: { list: () => ({ sendAs: (input.sendAs || []).map(e => ({ sendAsEmail: e })) }) } },
  },
};

const AdminDirectory = {
  Members: {
    list: group => {
      if (!groups[group]) throw new Error('Resource Not Found: groupKey');
      return { members: groups[group].map(e => ({ email: e, type: groups[e] ? 'GROUP' : 'USER' })) };
    },
  },
};

// The threads sheet, as the Sheets API sees it: tabs of rows of strings.
const book = sheets ? JSON.parse(JSON.stringify(sheets)) : {};
let bookMade = !!sheets;
const tabOf = range => {
  const tab = range.split('!')[0];
  if (!book[tab]) throw new Error(`No tab ${tab}`);
  return book[tab];
};
const Sheets = {
  Spreadsheets: {
    create: resource => {
      if (bookMade) throw new Error('Made twice');
      bookMade = true;
      const made = {};
      for (const tab of resource.sheets) {
        made[tab.properties.title] = [tab.data[0].rowData[0].values.map(v => v.userEnteredValue.stringValue)];
      }
      Object.assign(book, made);
      return { spreadsheetId: 'sheet-1' };
    },
    Values: {
      get: (id, range) => ({ values: tabOf(range).map(r => r.slice()) }),
      append: (body, id, range, opts) => {
        if (opts.valueInputOption !== 'RAW') throw new Error('Not RAW');
        body.values.forEach(row => tabOf(range).push(row.map(String)));
      },
      update: (body, id, range, opts) => {
        if (opts.valueInputOption !== 'RAW') throw new Error('Not RAW');
        const rows = tabOf(range);
        const row = Number(/!A(\d+)$/.exec(range)[1]);
        while (rows.length < row) rows.push([]);
        rows[row - 1] = body.values[0].map(String);
      },
    },
  },
};

const triggers = [];
const context = {
  Gmail, AdminDirectory, Sheets,
  PropertiesService: { getScriptProperties: () => ({
    getProperty: k => (k in props ? props[k] : null),
    setProperty: (k, v) => { props[k] = String(v); },
  }) },
  LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => null }) },
  Session: { getScriptTimeZone: () => 'UTC', getEffectiveUser: () => ({ getEmail: () => context.ME }) },
  Utilities: {
    getUuid: () => '1234-5678',
    formatDate: (d, zone, fmt) => new Date(d).toISOString().slice(0, 16).replace('T', ' '),
  },
  ScriptApp: {
    getProjectTriggers: () => triggers,
    deleteTrigger: t => triggers.splice(triggers.indexOf(t), 1),
    newTrigger: name => {
      const t = { getHandlerFunction: () => name };
      const chain = { timeBased: () => chain, everyMinutes: () => chain, create: () => { triggers.push(t); return t; } };
      return chain;
    },
  },
  console: {
    log: (...a) => logs.push(a.join(' ')),
    warn: (...a) => logs.push(a.join(' ')),
    error: (...a) => errors.push(a.join(' ')),
  },
  Date: FakeDate,
  Math,
};
vm.createContext(context);
for (const file of ['thread_rules.gs', 'email_threads.gs']) {
  vm.runInContext(fs.readFileSync(path.join(dir, file), 'utf8'), context, { filename: file });
}
context.ME = `admin@${vm.runInContext('DOMAIN', context)}`;
for (const name of input.run || []) vm.runInContext(`${name}()`, context);

const sheetsOut = book;
process.stdout.write(JSON.stringify({ sent, mailbox, props, sheets: sheetsOut, labels: labels.slice(2),
  logs, errors }));
