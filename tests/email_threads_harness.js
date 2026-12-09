/**
 * Runs the email_threads Apps Script under Node, against stand-ins for
 * Gmail, the Admin SDK, GroupsApp, the threads sheet, and the script's
 * properties (tests/test_email_threads.py).
 *
 * Reads JSON on stdin: { mailbox: [{ id, raw (base64url), text, labels,
 * new }], groups: { address: [member addresses] } (the Workspace's),
 * outside: { address: [members] or "hidden" } (groups elsewhere),
 * sendAs: [addresses], props: {}, sheets: { tab: rows }, now (ISO),
 * run: [function names] }.
 * Messages marked new are the ones Gmail's history lists as just added.
 * Writes { sent: [{ id, raw }], mailbox, props, sheets, logs, errors }.
 */
const vm = require('vm'), fs = require('fs'), path = require('path');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const dir = path.join(__dirname, '..', 'email_threads');

const mailbox = input.mailbox || [];
const groups = input.groups || {};
const outside = input.outside || {};
const props = Object.assign({}, input.props);
const sheets = input.sheets || null;
const sent = [], logs = [], errors = [];
const labels = [{ id: 'INBOX', name: 'INBOX' }, { id: 'SENT', name: 'SENT' }];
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
      list: () => ({
        history: mailbox.filter(m => m.new).map(m => ({ messagesAdded: [{ message: { id: m.id } }] })),
        historyId: '600',
      }),
    },
    Labels: {
      list: () => ({ labels }),
      create: (label) => { const made = { id: 'Label_1', name: label.name }; labels.push(made); return made; },
    },
    Messages: {
      get: (user, id, opts) => {
        const m = find(id);
        if (opts.format === 'raw') return { id, raw: m.raw, labelIds: m.labels };
        const wanted = (opts.metadataHeaders || []).map(h => h.toLowerCase());
        return { id, labelIds: m.labels, payload: { headers: headersOf(m.raw)
          .filter(h => wanted.includes(h.name.toLowerCase())) } };
      },
      list: () => ({ messages: mailbox.filter(m => !(m.labels || []).includes('Label_1'))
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
        mailbox.push({ id, raw: resource.raw, labels: ['SENT'], text: '' });
        return { id };
      },
    },
    Settings: { SendAs: { list: () => ({ sendAs: (input.sendAs || []).map(e => ({ sendAsEmail: e })) }) } },
  },
};

const GmailApp = { getMessageById: id => ({ getPlainBody: () => find(id).text || '' }) };

const AdminDirectory = {
  Groups: {
    get: email => { if (!groups[email]) throw new Error('Resource Not Found: groupKey'); return { email }; },
  },
  Members: {
    list: group => {
      if (!groups[group]) throw new Error('Resource Not Found: groupKey');
      return { members: groups[group].map(e => ({ email: e, type: groups[e] ? 'GROUP' : 'USER' })) };
    },
  },
};

const GroupsApp = {
  getGroupByEmail: email => {
    const members = outside[email];
    if (!members || members === 'hidden') throw new Error(`No permission to see ${email}`);
    return { hasUser: e => members.includes(e), getUsers: () => members };
  },
};

function makeSheet(name, rows) {
  const sheet = {
    rows,
    setName: n => { sheet.name = n; return sheet; },
    name,
    getDataRange: () => ({ getValues: () => sheet.rows.map(r => r.slice()) }),
    getLastRow: () => sheet.rows.length,
    appendRow: row => { sheet.rows.push(row.slice()); return sheet; },
    setFrozenRows: () => sheet,
    getRange: (r, c, nr, nc) => ({
      setValues: values => {
        values.forEach((row, i) => {
          while (sheet.rows.length < r + i) sheet.rows.push([]);
          row.forEach((v, j) => { sheet.rows[r + i - 1][c + j - 1] = v; });
        });
        return { setFontWeight: () => null };
      },
    }),
  };
  return sheet;
}

const book = { tabs: [] };
if (sheets) for (const name of Object.keys(sheets)) book.tabs.push(makeSheet(name, sheets[name]));
Object.assign(book, {
  getSheetByName: n => book.tabs.find(t => t.name === n) || null,
  getSheets: () => book.tabs,
  insertSheet: n => { const s = makeSheet(n, []); book.tabs.push(s); return s; },
  getId: () => 'sheet-1',
  getUrl: () => 'https://docs.google.com/spreadsheets/d/sheet-1',
});

const SpreadsheetApp = {
  openById: () => book,
  create: () => { book.tabs.push(makeSheet('Sheet1', [])); return book; },
};

const triggers = [];
const context = {
  Gmail, GmailApp, AdminDirectory, GroupsApp, SpreadsheetApp,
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

const sheetsOut = {};
for (const tab of book.tabs) {
  sheetsOut[tab.name] = tab.rows.map(r => r.map(v => (v instanceof Date ? v.toISOString() : v)));
}
process.stdout.write(JSON.stringify({ sent, mailbox, props, sheets: sheetsOut, logs, errors }));
