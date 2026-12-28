/**
 * Explorers Sync — pure rules (no Apps Script services), so they can be
 * tested under Node (tests/test_explorers_rules.py).
 *
 *   - reading the contact list (its CSV export): the heading row, the
 *     Status column, and the addresses in its email columns;
 *   - deciding who to add to explorers@ and who to take off;
 *   - writing the report emailed after a run.
 */

// Statuses whose addresses belong on explorers@.
const SYNC_STATUSES = ['Explorer', 'Waitlist'];
// The other statuses expected: an address with one of these (and no
// status above) is taken off explorers@, as is one the sheet doesn't list.
// Any other status is reported, and its addresses left as they are.
const OTHER_STATUSES = ['Renting', 'Member', 'Member & Consultant'];
// A run that would make more changes than this makes none, and reports
// them instead (a sheet emptied or rearranged by mistake, say). The
// MAX_CHANGES Script Property replaces it.
const DEFAULT_MAX_CHANGES = 10;

const ADDRESS_PATTERN = /[^\s,;<>()"']+@[^\s,;<>()"']+\.[^\s,;<>()"']+/g;
const GMAIL_DOMAINS = ['gmail.com', 'googlemail.com'];

/**
 * The contact list's addresses and statuses, from the rows of its CSV
 * export: { entries: [{ address, status, row }], unexpected: [{ status,
 * addresses, row }] }, or { error } if it doesn't look like the contact
 * list. The headings are the first row with an email heading (rows above
 * it, such as a note, are skipped); the addresses are in every column
 * whose heading contains "email" or "e-mail" (a cell may hold several),
 * and the status in the "Status" column. `row` counts from 1, as the sheet
 * does. A row with addresses and a status that isn't expected (or none)
 * goes in `unexpected`, and its addresses aren't added or taken off. A
 * sheet with no addresses at all is an error, since it would otherwise
 * take everyone off.
 */
function contactListEntries(rows) {
  const headerIndex = rows.findIndex(r => r.some(isEmailHeading));
  if (headerIndex < 0) return { error: 'no column with "email" in its heading' };
  const headings = rows[headerIndex].map(h => h.trim());
  const emailColumns = headings.map((h, i) => (isEmailHeading(h) ? i : -1)).filter(i => i >= 0);
  const statusColumn = headings.findIndex(h => h.toLowerCase() === 'status');
  if (statusColumn < 0) return { error: 'no "Status" column' };
  const expected = SYNC_STATUSES.concat(OTHER_STATUSES);
  const entries = [];
  const unexpected = [];
  rows.slice(headerIndex + 1).forEach((cells, i) => {
    const row = headerIndex + i + 2;
    const addresses = [];
    emailColumns.forEach(c => addresses.push(...((cells[c] || '').match(ADDRESS_PATTERN) || [])));
    if (!addresses.length) return;
    const raw = (cells[statusColumn] || '').trim().replace(/\s+/g, ' ');
    const status = expected.find(s => s.toLowerCase() === raw.toLowerCase());
    if (!status) {
      unexpected.push({ status: raw, addresses, row });
      return;
    }
    addresses.forEach(address => entries.push({ address, status, row }));
  });
  if (!entries.length && !unexpected.length) return { error: 'no addresses in it' };
  return { entries, unexpected };
}

/**
 * The CSV export link of a Google Sheets link: of the tab its gid names,
 * or else of the first tab (which needn't be gid 0: that's only the
 * first tab a sheet was made with, and asking for a gid the sheet doesn't
 * have gives HTTP 400). An export link in another format (such as the TSV one
 * the archived Python scripts used) is changed to CSV; a link that isn't
 * a Sheets link is kept.
 */
function csvExportUrl(url) {
  if (url.includes('/export?')) return url.replace(/([?&])format=[^&#]*/, '$1format=csv');
  const id = url.match(/spreadsheets\/d\/([^/?#\s]+)/);
  if (!id) return url;
  const gid = url.match(/[#&?]gid=(\d+)/);
  return `https://docs.google.com/spreadsheets/d/${id[1]}/export?format=csv${gid ? `&gid=${gid[1]}` : ''}`;
}

function isEmailHeading(heading) {
  return (heading || '').toLowerCase().replace(/[\s_-]/g, '').includes('email');
}

/**
 * An address as compared: lowercase, and for Gmail without the dots and
 * any "+suffix" in its name (Gmail ignores both), so that two spellings of
 * one address match.
 */
function normalizeEmail(email) {
  const lower = (email || '').trim().toLowerCase();
  const at = lower.lastIndexOf('@');
  if (at < 0) return lower;
  let local = lower.slice(0, at);
  const domain = lower.slice(at + 1);
  if (!GMAIL_DOMAINS.includes(domain)) return lower;
  local = local.split('+')[0].replace(/\./g, '');
  return `${local}@gmail.com`;
}

/**
 * The rows of CSV text, each an array of cells: quoted cells may hold
 * commas, quotes (doubled), and line breaks.
 */
function parseCsv(text) {
  const rows = [];
  let row = [];
  let cell = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') {
        quoted = false;
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      quoted = true;
    } else if (ch === ',') {
      row.push(cell);
      cell = '';
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
    } else {
      cell += ch;
    }
  }
  if (cell || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}

/**
 * What to change on explorers@: { add: [address], remove: [address] }.
 * `members` are the group's members as the Directory API lists them
 * ({ email, role, type }). An address on an Explorer or Waitlist row is
 * added if it isn't a member. A member whose address isn't on such a row
 * is taken off, whether the sheet lists it with another expected status or
 * doesn't list it at all, but only if it's an ordinary member: owners,
 * managers, and groups are never taken off, nor is anyone the sheet lists
 * with an unexpected status.
 */
function planSync(contactList, members) {
  const wanted = new Map();
  contactList.entries.filter(e => SYNC_STATUSES.includes(e.status)).forEach(e => {
    const key = normalizeEmail(e.address);
    if (!wanted.has(key)) wanted.set(key, e.address);
  });
  const unclear = new Set();
  contactList.unexpected.forEach(u => u.addresses.forEach(a => unclear.add(normalizeEmail(a))));
  const memberKeys = new Set(members.map(m => normalizeEmail(m.email)));
  const add = [...wanted].filter(([key]) => !memberKeys.has(key)).map(([, address]) => address);
  const remove = members
    .filter(m => m.email && (m.role || 'MEMBER') === 'MEMBER' && (m.type || 'USER') === 'USER')
    .filter(m => {
      const key = normalizeEmail(m.email);
      return !wanted.has(key) && !unclear.has(key);
    })
    .map(m => m.email);
  return { add, remove };
}

/**
 * The email reporting a run: { subject, body }, or null if there's
 * nothing to report. `result` has the group's address, what was (or, with
 * `preview` or `tooMany`, would be) added and removed, the failures
 * ({ address, error }), the unexpected statuses, and the most changes a
 * run may make.
 */
function syncReport(result) {
  const { group, add, remove, failures, unexpected, tooMany, maxChanges, preview } = result;
  if (!add.length && !remove.length && !failures.length && !unexpected.length) return null;
  const lines = [];
  const changed = !(tooMany || preview);
  if (tooMany) {
    lines.push(`Nothing was changed: these ${add.length + remove.length} changes are more ` +
      `than the ${maxChanges} a run may make. If they're right, set the MAX_CHANGES ` +
      'Script Property higher for one run (then delete it), or make them by hand.', '');
  }
  if (add.length) {
    lines.push(changed ? `Added to ${group}:` : `Would add to ${group}:`);
    add.forEach(a => lines.push(`  + ${a}`));
    lines.push('');
  }
  if (remove.length) {
    lines.push(changed ? `Removed from ${group}:` : `Would remove from ${group}:`);
    remove.forEach(a => lines.push(`  - ${a}`));
    lines.push('', `(Not on a row of the contact list with Status ${SYNC_STATUSES.join(' or ')}. ` +
      'To keep someone on the group, give them such a row.)', '');
  }
  if (failures.length) {
    lines.push('Failed:');
    failures.forEach(f => lines.push(`  ${f.address}: ${f.error}`));
    lines.push('');
  }
  if (unexpected.length) {
    lines.push('Rows of the contact list with a Status that isn\'t one of ' +
      `${SYNC_STATUSES.concat(OTHER_STATUSES).join(', ')} ` +
      '(their addresses are left as they are on the group):');
    unexpected.forEach(u => lines.push(
      `  row ${u.row}: ${u.status ? `"${u.status}"` : '(blank)'}: ${u.addresses.join(', ')}`));
    lines.push('');
  }
  const parts = [];
  if (add.length || remove.length) parts.push(tooMany ? 'too many changes' : 'membership changes');
  if (failures.length) parts.push('failures');
  if (unexpected.length) parts.push('unexpected statuses');
  return {
    subject: `${preview ? '[Preview] ' : ''}${group}: ${parts.join(', ')}`,
    body: lines.join('\n').trim() + '\n',
  };
}
