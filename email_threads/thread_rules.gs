/**
 * Email Threads — pure rules (no Apps Script services), so they can be
 * tested under Node (tests/test_email_threads_rules.py).
 *
 *   - reading a message: its header block, addresses, encoded words, which
 *     alias (and thread code) it was sent to, whether it's an automatic
 *     reply, and its own text without the quoted part;
 *   - finding a message's thread: by the code in the address, by its
 *     In-Reply-To and References;
 *   - deciding who's in a thread and who gets a reply;
 *   - writing the emails: the note on a thread's first message, the
 *     summary for someone joining, and the notes back to a sender; and
 *     building a message to send, with the original's text and formatting
 *     (with the note about the thread at its top or end) and its
 *     attachments.
 *
 * Bytes are arrays of numbers; signed ones (as Apps Script's Utilities give
 * them) are read as unsigned, and what's built is unsigned.
 */

// A thread closes this long after its last message.
const CLOSE_AFTER_DAYS = 90;
// Thread codes: no letters and digits that are easy to confuse (l, 1, o, 0, i).
const CODE_ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789';
const CODE_LENGTH = 4;
// Headers that can name the address a message was delivered to (one sent
// in Bcc is named only in these).
const DELIVERY_HEADERS = ['Delivered-To', 'X-Original-To', 'X-Gm-Original-To'];
// Message-IDs this script makes start with this, so it can know its own
// messages when a list sends them back.
const OWN_MESSAGE_ID_PREFIX = 'thread.';
// The sheet's columns for a thread, in order.
const THREAD_COLUMNS = ['Code', 'Alias', 'Subject', 'Started', 'Initiator', 'People',
  'Message-IDs', 'Last message', 'Status'];

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

/**
 * The addresses in the named headers (such as To and Cc), in order.
 */
function addressList(headers, names) {
  const found = [];
  for (const name of names) {
    for (const value of headerValues(headers, name)) found.push(...parseAddressList(value));
  }
  return found;
}

/**
 * The alias an address is, or is a "+code" address of: { alias, code },
 * with code null for the bare alias; or null. aliases are objects with an
 * `address` (lower case).
 */
function aliasMatch(email, aliases) {
  const m = /^([^@+]+)(?:\+([^@]*))?@(.+)$/.exec(String(email || '').trim().toLowerCase());
  if (!m) return null;
  const base = `${m[1]}@${m[3]}`;
  const alias = aliases.find(a => a.address === base);
  if (!alias) return null;
  return { alias, code: m[2] ? m[2] : null };
}

/**
 * Which alias a message was sent to, from its delivery headers (see
 * DELIVERY_HEADERS) and its To and Cc: { alias, code }, preferring an
 * address with a thread code; or null.
 */
function aliasRecipient(headers, aliases) {
  const matches = [];
  for (const name of DELIVERY_HEADERS) {
    for (const value of headerValues(headers, name)) {
      const match = aliasMatch(value.replace(/[<>]/g, ''), aliases);
      if (match) matches.push(match);
    }
  }
  for (const person of addressList(headers, ['To', 'Cc'])) {
    const match = aliasMatch(person.email, aliases);
    if (match) matches.push(match);
  }
  return matches.find(m => m.code) || matches[0] || null;
}

/**
 * A string's bytes, for text known to be ASCII (header lines).
 */
function asciiBytes(text) {
  const out = new Array(text.length);
  for (let i = 0; i < text.length; i++) out[i] = text.charCodeAt(i) & 0x7f;
  return out;
}

/**
 * Bytes from base64, standard or URL-safe, with or without padding.
 */
function base64Decode(text) {
  const clean = String(text).replace(/-/g, '+').replace(/_/g, '/').replace(/[^A-Za-z0-9+/]/g, '');
  const out = [];
  let buffer = 0;
  let bits = 0;
  for (let i = 0; i < clean.length; i++) {
    buffer = (buffer << 6) | B64.indexOf(clean[i]);
    bits += 6;
    if (bits >= 8) {
      bits -= 8;
      out.push((buffer >> bits) & 0xff);
    }
  }
  return out;
}

/**
 * Base64 of bytes; split into lines of lineLength characters if given
 * (76 in a message body), joined by CRLF; URL-safe if urlSafe.
 */
function base64Encode(bytes, lineLength, urlSafe) {
  const chunks = [];
  let line = [];
  const flush = () => { chunks.push(line.join('')); line = []; };
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes[i] & 0xff;
    const b = i + 1 < bytes.length ? bytes[i + 1] & 0xff : 0;
    const c = i + 2 < bytes.length ? bytes[i + 2] & 0xff : 0;
    const n = (a << 16) | (b << 8) | c;
    line.push(B64[(n >> 18) & 63], B64[(n >> 12) & 63],
      i + 1 < bytes.length ? B64[(n >> 6) & 63] : '=',
      i + 2 < bytes.length ? B64[n & 63] : '=');
    if (lineLength && line.length >= lineLength) flush();
  }
  if (line.length) flush();
  let text = chunks.join(lineLength ? '\r\n' : '');
  if (urlSafe) text = text.replace(/\+/g, '-').replace(/\//g, '_');
  return text;
}

/**
 * A message as bytes. opts:
 *   headers   [[name, value]], already encoded (see encodePhrase,
 *             encodeSubject, formatAddress)
 *   note      text: the whole message, or the note about the thread (UTF-8)
 *   entity    optional: the original message's body to pass on, as
 *             { headers: [[name, value]] (its Content-* headers), body: bytes,
 *             hasNote }. With hasNote (see rebuildEntity), the note is
 *             already in it, and it's the message's body as it is;
 *             otherwise the note is a text part of its own, after it (or
 *             before it, if atTop), in a multipart/mixed message
 *   atTop     whether the note goes before the entity
 *   boundary  the multipart boundary, for an entity without the note
 * Without an entity, the message is the note alone, as text/plain.
 */
function buildMessage(opts) {
  const head = opts.headers.map(([name, value]) => `${name}: ${value}`);
  head.push('MIME-Version: 1.0');
  const noteBody = base64Encode(utf8Encode(opts.note), 76);
  const textHeaders = ['Content-Type: text/plain; charset="UTF-8"',
    'Content-Transfer-Encoding: base64'];
  if (!opts.entity) {
    // With an HTML version too, so mail programs flow its paragraphs to
    // the window rather than showing the plain text's lines as they are.
    const htmlHeaders = ['Content-Type: text/html; charset="UTF-8"',
      'Content-Transfer-Encoding: base64'];
    const html = base64Encode(utf8Encode(textToHtml(opts.note)), 76);
    const b = opts.boundary || '=_thread_alt';
    return asciiBytes([...head, `Content-Type: multipart/alternative; boundary="${b}"`, '',
      `--${b}`, ...textHeaders, '', noteBody, `--${b}`, ...htmlHeaders, '', html, `--${b}--`, '']
      .join('\r\n'));
  }
  if (opts.entity.hasNote) {
    const out = asciiBytes(head.join('\r\n') + '\r\n');
    const entityHead = utf8Encode(
      opts.entity.headers.map(([name, value]) => `${name}: ${value}`).join('\r\n') + '\r\n\r\n');
    for (const b of entityHead) out.push(b);
    for (const b of opts.entity.body) out.push(b & 0xff);
    return out;
  }
  const boundary = opts.boundary;
  const encoding = (headerValue(opts.entity.headers, 'Content-Transfer-Encoding') || '')
    .trim().toLowerCase();
  head.push(`Content-Type: multipart/mixed; boundary="${boundary}"`);
  if (encoding === '8bit' || encoding === 'binary') head.push(`Content-Transfer-Encoding: ${encoding}`);
  const notePart = [`--${boundary}`, ...textHeaders, '', noteBody];
  const before = [...head, '', ...(opts.atTop ? notePart : []), `--${boundary}`,
    ...opts.entity.headers.map(([name, value]) => `${name}: ${value}`), '', ''].join('\r\n');
  const after = ['', ...(opts.atTop ? [] : notePart), `--${boundary}--`, ''].join('\r\n');
  const out = utf8Encode(before);
  const body = opts.entity.body;
  for (let i = 0; i < body.length; i++) out.push(body[i] & 0xff);
  for (const b of asciiBytes(after)) out.push(b);
  return out;
}

/**
 * The note sent back for a reply to a closed thread.
 */
function closedNote(aliasAddress) {
  return `This thread closed after ${CLOSE_AFTER_DAYS} days without a message, so your ` +
    'reply wasn\'t passed on to anyone.\n\n' +
    `To take it up again, start a new thread by writing to ${aliasAddress}.\n`;
}

/**
 * Text from a part's bytes, by the charset in its Content-Type value:
 * UTF-8 (the default) and US-ASCII, or ISO-8859-1 and Windows-1252 (read
 * as ISO-8859-1); null for any other.
 */
function decodeText(bytes, contentType) {
  const charset = ((/charset\s*=\s*"?([^";\s]+)/i.exec(contentType || '') || [])[1] || 'utf-8')
    .toLowerCase();
  if (/^(utf-?8|us-ascii|ascii)$/.test(charset)) return utf8Decode(bytes);
  if (/^(iso-8859-1|latin-?1|windows-1252|cp1252)$/.test(charset)) {
    return bytes.map(b => String.fromCharCode(b & 0xff)).join('');
  }
  return null;
}

/**
 * A header value with its RFC 2047 encoded words (=?UTF-8?B?...?=)
 * decoded; UTF-8, US-ASCII, and ISO-8859-1 are understood, others are left
 * as they are.
 */
function decodeWords(value) {
  const text = String(value || '').replace(/(=\?[^?]+\?[BbQq]\?[^?]*\?=)\s+(?==\?)/g, '$1');
  return text.replace(/=\?([^?]+)\?([BbQq])\?([^?]*)\?=/g, (whole, charset, kind, data) => {
    let bytes;
    if (kind.toUpperCase() === 'B') {
      bytes = base64Decode(data);
    } else {
      bytes = [];
      const q = data.replace(/_/g, ' ');
      for (let i = 0; i < q.length; i++) {
        if (q[i] === '=' && /^[0-9A-Fa-f]{2}$/.test(q.substr(i + 1, 2))) {
          bytes.push(parseInt(q.substr(i + 1, 2), 16));
          i += 2;
        } else {
          bytes.push(q.charCodeAt(i) & 0xff);
        }
      }
    }
    const cs = charset.toLowerCase().replace(/\*.*$/, '');
    if (cs === 'utf-8' || cs === 'utf8') return utf8Decode(bytes);
    if (cs === 'us-ascii' || cs === 'iso-8859-1' || cs === 'latin1') {
      return bytes.map(b => String.fromCharCode(b)).join('');
    }
    return whole;
  });
}

/**
 * Text for a header's display name: quoted if it's ASCII, otherwise
 * encoded words.
 */
function encodePhrase(text) {
  const clean = String(text).replace(/[\r\n]+/g, ' ').trim();
  if (/^[\x20-\x7e]*$/.test(clean)) return `"${clean.replace(/(["\\])/g, '\\$1')}"`;
  return encodeWordsB(clean);
}

/**
 * A Subject header's value: as is if it's ASCII, otherwise encoded words.
 */
function encodeSubject(text) {
  const clean = String(text).replace(/[\r\n]+/g, ' ').trim();
  if (/^[\x20-\x7e]*$/.test(clean)) return clean;
  return encodeWordsB(clean);
}

/**
 * Text as UTF-8 base64 encoded words, each short enough for a header line,
 * without splitting a character between words.
 */
function encodeWordsB(text) {
  const words = [];
  let chunk = [];
  for (const ch of Array.from(text)) {
    const bytes = utf8Encode(ch);
    if (chunk.length + bytes.length > 45) {
      words.push(chunk);
      chunk = [];
    }
    chunk.push(...bytes);
  }
  if (chunk.length) words.push(chunk);
  return words.map(bytes => `=?UTF-8?B?${base64Encode(bytes)}?=`).join('\r\n ');
}

/**
 * Where a message's header block ends: { headerEnd, bodyStart }, the index
 * of the blank line and of the body's first byte.
 */
function findHeaderEnd(bytes) {
  for (let i = 0; i < bytes.length; i++) {
    if ((bytes[i] & 0xff) !== 10) continue;
    if ((bytes[i + 1] & 0xff) === 10) return { headerEnd: i, bodyStart: i + 2 };
    if ((bytes[i + 1] & 0xff) === 13 && (bytes[i + 2] & 0xff) === 10) {
      return { headerEnd: i, bodyStart: i + 3 };
    }
  }
  return { headerEnd: bytes.length, bodyStart: bytes.length };
}

/**
 * The note put on a thread's first message, for its audience.
 */
function firstNote() {
  return '[This is a "thread" message: it went to the whole list, but replies go only to ' +
    'the sender and others who reply. To get the replies without posting, reply with just ' +
    'the word "follow".]\n';
}

/**
 * An address for a header: "Name" <email>, or the email alone.
 */
function formatAddress(person) {
  return person.name ? `${encodePhrase(person.name)} <${person.email}>` : person.email;
}

/**
 * People as text, "Name <email>" each, joined by separator (a new line by
 * default, as in the sheet).
 */
function formatPeople(people, separator) {
  return people.map(formatPerson).join(separator === undefined ? '\n' : separator);
}

/**
 * One person as "Name <email>", or the email alone.
 */
function formatPerson(person) {
  return person.name ? `${person.name} <${person.email}>` : person.email;
}

/**
 * Whether people includes this email address.
 */
function hasPerson(people, email) {
  const e = String(email).toLowerCase();
  return people.some(p => p.email === e);
}

/**
 * A header's first value (raw, not decoded), or null.
 */
function headerValue(headers, name) {
  const values = headerValues(headers, name);
  return values.length ? values[0] : null;
}

/**
 * All of a header's values (raw, not decoded), in order.
 */
function headerValues(headers, name) {
  const lower = name.toLowerCase();
  return headers.filter(([n]) => n.toLowerCase() === lower).map(([, v]) => v);
}

/**
 * Plain text from HTML: line breaks for breaks, and where a paragraph, list
 * item, or other block starts or ends (one where blocks meet), the rest of
 * the markup taken out, and the common entities decoded.
 */
function htmlToText(html) {
  return String(html || '')
    .replace(/<(style|script|head)\b[\s\S]*?<\/\1>/gi, '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/?(p|div|li|tr|h[1-6]|blockquote)\b[^>]*>/gi, '\u0001')
    .replace(/<[^>]*>/g, '')
    .replace(/\u0001(?:[ \t]*\u0001)*/g, '\n')
    .replace(/&nbsp;/gi, ' ').replace(/&lt;/gi, '<').replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"').replace(/&#39;|&apos;/gi, "'")
    .replace(/&#(\d+);/g, (m, n) => String.fromCodePoint(Number(n)))
    .replace(/&#x([0-9a-f]+);/gi, (m, n) => String.fromCodePoint(parseInt(n, 16)))
    .replace(/&amp;/gi, '&')
    .replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

/**
 * HTML with the note (plain text) put at the end of its body, after
 * everything in it, quoted or forwarded messages included; at the top of
 * its body if atTop.
 */
function htmlWithNote(html, note, atTop) {
  const escaped = String(note).trim().replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/\n/g, '<br>');
  const block = `<div style="color:#555">${escaped}</div>`;
  if (atTop) {
    const body = /<body\b[^>]*>/i.exec(html);
    const at = body ? body.index + body[0].length : 0;
    return html.slice(0, at) + block + '<br>' + html.slice(at);
  }
  const end = /<\/body>/i.exec(html);
  const at = end ? end.index : html.length;
  return html.slice(0, at) + '<br>' + block + '<br>' + html.slice(at);
}

/**
 * Whether a part (in Gmail's "full" format) is an attachment: it has a
 * file name, or says so.
 */
function isAttachmentPart(part) {
  return !!part.filename ||
    /attachment/i.test(headerValue(partHeaders(part), 'Content-Disposition') || '');
}

/**
 * Whether a message was sent automatically: an out-of-office or other
 * automatic reply, a bounce, or a list's bulk mail.
 */
function isAutomatic(headers) {
  const auto = (headerValue(headers, 'Auto-Submitted') || '').trim().toLowerCase();
  if (auto && auto !== 'no') return true;
  const precedence = (headerValue(headers, 'Precedence') || '').trim().toLowerCase();
  if (['bulk', 'junk', 'list', 'auto_reply'].includes(precedence)) return true;
  if (headerValue(headers, 'X-Autoreply') || headerValue(headers, 'X-Autorespond') ||
      headerValue(headers, 'X-Auto-Response-Suppress') && /\b(all|oof|autoreply)\b/i
        .test(headerValue(headers, 'X-Auto-Response-Suppress'))) {
    return true;
  }
  const from = addressList(headers, ['From'])[0];
  if (from && /^(mailer-daemon|postmaster)@/i.test(from.email)) return true;
  const type = (headerValue(headers, 'Content-Type') || '').toLowerCase();
  return /multipart\/report/.test(type);
}

/**
 * Whether a thread is closed: marked so, or quiet for CLOSE_AFTER_DAYS.
 */
function isClosed(thread, now) {
  if (thread.status === 'closed') return true;
  const last = new Date(thread.lastMessage).getTime();
  return now.getTime() - last > CLOSE_AFTER_DAYS * 24 * 3600 * 1000;
}

/**
 * Whether a reply asks to follow the thread without being passed on: its
 * own text is the word "follow" alone, or with a short signature after it.
 */
function isFollowReply(text) {
  return isOneWordReply(text, 'follow');
}

/**
 * Whether a reply's own text (without the quoted part) is word alone, or
 * with a signature after it: any length after a "--" line, otherwise short,
 * not counting its links. The word may be in quotation marks (as the
 * script's notes write it) or bold or italic ("*follow*" in plain text).
 * Invisible characters are ignored, and any kind of line break counts.
 */
function isOneWordReply(text, word) {
  const visible = String(text || '').replace(/[\p{Cf}\ufffc]/gu, '')
    .replace(/\r\n?|[\u2028\u2029]/g, '\n');
  const own = stripQuoted(visible)
    .split(/^--[ \t]*$/m)[0]
    .replace(/<?\b(?:https?:\/\/|mailto:)[^\s>]*>?|\[cid:[^\]]*\]/gi, '').trim();
  const mark = '["\'*_\\u201c\\u201d\\u2018\\u2019]*';
  return new RegExp(`^${mark}${word}${mark}[.!]?${mark}$`, 'i').test(own.split('\n')[0].trim()) &&
    own.length <= 200;
}

/**
 * Whether a Message-ID is one this script made (see newMessageId).
 */
function isOwnMessageId(id, domain) {
  const clean = String(id || '').trim().replace(/^<|>$/g, '').toLowerCase();
  return clean.startsWith(OWN_MESSAGE_ID_PREFIX) && clean.endsWith(`@${domain.toLowerCase()}`);
}

/**
 * Whether a reply asks to leave the thread: its own text (without the
 * quoted part) is the word "stop" alone, or with a short signature after it.
 */
function isStopReply(text) {
  return isOneWordReply(text, 'stop');
}

/**
 * The Message-IDs in a header such as References, in order, with their
 * angle brackets.
 */
function messageIdList(value) {
  return String(value || '').match(/<[^<>\s]+>/g) || [];
}

/**
 * A new thread code not in taken (a Set), from random(), a function
 * returning [0, 1).
 */
function newCode(taken, random) {
  for (;;) {
    let code = '';
    for (let i = 0; i < CODE_LENGTH; i++) {
      code += CODE_ALPHABET[Math.floor(random() * CODE_ALPHABET.length)];
    }
    if (!taken.has(code)) return code;
  }
}

/**
 * A new Message-ID, <thread.…@domain>, recognized by isOwnMessageId.
 */
function newMessageId(domain, random, now) {
  const tail = Math.floor(random() * 1e12).toString(36);
  return `<${OWN_MESSAGE_ID_PREFIX}${now.getTime().toString(36)}.${tail}@${domain}>`;
}

/**
 * The line put above a message sent on to the admins instead of being
 * passed on, saying why.
 */
function notPassedOnNote(reason) {
  return `[Not passed on: ${reason}]\n`;
}

/**
 * The addresses in a header value: [{ name, email }], email in lower case,
 * name decoded ('' if none). Handles quoted names, comments, and groups.
 */
function parseAddressList(value) {
  const items = [];
  let current = '';
  let quoted = false;
  let angle = 0;
  let comment = 0;
  const text = String(value || '');
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      current += ch;
      if (ch === '\\' && i + 1 < text.length) current += text[++i];
      else if (ch === '"') quoted = false;
      continue;
    }
    if (ch === '"') quoted = true;
    else if (ch === '(') comment++;
    else if (ch === ')' && comment) comment--;
    else if (ch === '<') angle++;
    else if (ch === '>' && angle) angle--;
    if ((ch === ',' || ch === ';') && !angle && !comment) {
      items.push(current);
      current = '';
      continue;
    }
    if (ch === ':' && !angle && !comment && !/@/.test(current)) {
      current = '';  // A group's name ("Friends: a@x, b@y;").
      continue;
    }
    current += ch;
  }
  items.push(current);
  const people = [];
  for (const item of items) {
    const angled = /<\s*([^<>\s]+@[^<>\s]+)\s*>/.exec(item);
    let email;
    let name;
    if (angled) {
      email = angled[1];
      name = item.slice(0, angled.index);
    } else {
      const bare = /([^\s<>()",;:]+@[^\s<>()",;:]+)/.exec(item.replace(/\([^)]*\)/g, ' '));
      if (!bare) continue;
      email = bare[1];
      const commented = /\(([^)]*)\)/.exec(item);
      name = commented ? commented[1] : '';
    }
    name = decodeWords(name.replace(/\([^)]*\)/g, ' ').trim());
    name = name.replace(/^"(.*)"$/s, '$1').replace(/\\(.)/g, '$1').replace(/\s+/g, ' ').trim();
    people.push({ name, email: email.toLowerCase() });
  }
  return people;
}

/**
 * A header block's lines as [[name, value]], folded lines unfolded, values
 * raw (not decoded).
 */
function parseHeaders(text) {
  const headers = [];
  for (const line of String(text).split(/\r?\n/)) {
    if (/^[ \t]/.test(line) && headers.length) {
      headers[headers.length - 1][1] += ' ' + line.trim();
      continue;
    }
    const colon = line.indexOf(':');
    if (colon <= 0) continue;
    headers.push([line.slice(0, colon).trim(), line.slice(colon + 1).trim()]);
  }
  return headers;
}

/**
 * People from the sheet's text, one "Name <email>" (or email) a line.
 */
function parsePeople(text) {
  return String(text || '').split(/\r?\n/).map(l => l.trim()).filter(Boolean).map(line => {
    const m = /^(.*)<([^<>]+)>\s*$/.exec(line);
    return m ? { name: m[1].trim(), email: m[2].trim().toLowerCase() }
      : { name: '', email: line.toLowerCase() };
  });
}

/**
 * A part's headers, from Gmail's "full" format, as [[name, value]].
 */
function partHeaders(part) {
  return (part.headers || []).map(h => [h.name, h.value]);
}

/**
 * Whether Google found that a message passed DMARC (its From address isn't
 * forged), from the Authentication-Results header Google adds on arrival.
 * Only the first such header counts: a sender can write others, which come
 * below it.
 */
function passesDmarc(headers) {
  const value = headerValue(headers, 'Authentication-Results') || '';
  // Without its comments, which can quote text from the message.
  const [server, ...results] = value.replace(/\([^()]*\)/g, ' ').split(';').map(s => s.trim());
  return server.toLowerCase() === 'mx.google.com' && results.some(r => /^dmarc=pass\b/i.test(r));
}

/**
 * A message's plain text, from Gmail's "full" format payload: its first
 * text/plain part that isn't an attachment, or else its first text/html
 * part with the markup taken out; '' if it has neither. A part's data is
 * base64 (as the Gmail API gives it) or bytes.
 */
function plainTextOf(payload) {
  const parts = [];
  const walk = part => {
    if (!part) return;
    parts.push(part);
    (part.parts || []).forEach(walk);
  };
  walk(payload);
  const textOf = part => {
    const data = (part.body || {}).data;
    if (!data) return '';
    const bytes = typeof data === 'string' ? base64Decode(data) : Array.from(data);
    const text = decodeText(bytes, headerValue(partHeaders(part), 'Content-Type'));
    return text === null ? bytes.map(b => String.fromCharCode(b & 0xff)).join('') : text;
  };
  const plain = parts.find(p => p.mimeType === 'text/plain' && !isAttachmentPart(p));
  if (plain) return textOf(plain);
  const html = parts.find(p => p.mimeType === 'text/html' && !isAttachmentPart(p));
  return html ? htmlToText(textOf(html)) : '';
}

/**
 * A message's body rebuilt from Gmail's "full" format, with the note in
 * its first plain-text part and its first HTML part, at their end (see
 * textWithNote, htmlWithNote), or at their top if atTop: { headers, body, hasNote }. The note goes inside
 * the message's own text because a list puts its footer at the end of the
 * first text part. dataOf(part) gives a part's bytes; boundary() a new
 * multipart boundary. Every part is written as base64, and one given the
 * note as UTF-8. hasNote is false when there's no text part it could go in
 * (then buildMessage puts it in a part of its own, after the body).
 */
function rebuildEntity(payload, dataOf, note, boundary, atTop) {
  const added = { 'text/plain': false, 'text/html': false };
  if (!note) added['text/plain'] = added['text/html'] = true;  // Nothing to add.
  const build = part => {
    const type = String(part.mimeType || 'text/plain').toLowerCase();
    if (type.startsWith('multipart/')) {
      const b = boundary();
      const out = [];
      const push = text => { for (const x of utf8Encode(text)) out.push(x); };
      for (const child of (part.parts || []).map(build)) {
        push(`--${b}\r\n${child.headers.map(([n, v]) => `${n}: ${v}`).join('\r\n')}\r\n\r\n`);
        for (const x of child.body) out.push(x);
        push('\r\n');
      }
      push(`--${b}--\r\n`);
      return { headers: [['Content-Type', `${type}; boundary="${b}"`]], body: out };
    }
    const headers = partHeaders(part).filter(([n]) =>
      /^content-(type|disposition|id|location|language|description)$/i.test(n));
    if (!headers.some(([n]) => /^content-type$/i.test(n))) headers.unshift(['Content-Type', type]);
    let bytes = dataOf(part);
    if (type in added && !added[type] && !isAttachmentPart(part)) {
      const text = decodeText(bytes, headerValue(headers, 'Content-Type'));
      if (text !== null) {
        bytes = utf8Encode(type === 'text/plain' ? textWithNote(text, note, atTop)
          : htmlWithNote(text, note, atTop));
        const i = headers.findIndex(([n]) => /^content-type$/i.test(n));
        headers[i] = ['Content-Type', `${type}; charset="UTF-8"`];
        added[type] = true;
      }
    }
    headers.push(['Content-Transfer-Encoding', 'base64']);
    return { headers, body: asciiBytes(base64Encode(bytes, 76)) };
  };
  const entity = build(payload);
  entity.hasNote = added['text/plain'] || added['text/html'];
  return entity;
}

/**
 * The References for a message in a thread: the first ID and the last
 * nine, so the header stays short.
 */
function referencesFor(ids) {
  if (ids.length <= 10) return ids.slice();
  return [ids[0], ...ids.slice(-9)];
}

/**
 * The note telling the admins that a reply to a thread is in Spam. info:
 * { from, email, subject, alias, mailbox }, from as "Name <email>", mailbox
 * the account whose Spam it's in.
 */
function spamNotice(info) {
  return `Gmail marked a reply to a thread on ${info.alias} as spam. Its sender isn't a ` +
    'member, so it hasn\'t been passed on to the others in the thread. The sender hasn\'t ' +
    'been told.\n\n' +
    `From: ${info.from}\nSubject: ${info.subject || '(no subject)'}\n\n` +
    `To see it, sign in to Gmail as ${info.mailbox} and search for: ` +
    `in:spam from:${info.email}\n\n` +
    'If it\'s genuine, click "Report not spam". It will then be passed on, within a minute ' +
    'or two.\n\n' +
    'If it isn\'t, or its sender has since sent it another way, delete it or leave it where ' +
    'it is. Gmail deletes spam after 30 days.\n';
}

/**
 * Who's in a new thread: its sender, then the others its first message was
 * addressed to, except those isExcluded(email) says to leave out (aliases,
 * groups, the audiences), each once.
 */
function startingPeople(sender, addressed, isExcluded) {
  const people = [sender];
  for (const person of addressed) {
    if (hasPerson(people, person.email) || isExcluded(person.email)) continue;
    people.push(person);
  }
  return people;
}

/**
 * The note sent to someone who's left a thread.
 */
function stopNote() {
  return 'You\'ve left this thread and won\'t get its replies. Reply "follow" to rejoin.\n';
}

/**
 * A reply's own text: the part before the quoted earlier messages ("On …
 * wrote:", "-----Original Message-----", Outlook's "From:" block), without
 * lines quoted with ">".
 */
function stripQuoted(text) {
  const lines = String(text || '').replace(/\r\n/g, '\n').split('\n');
  const kept = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*On\b.*\bwrote:\s*$/.test(line)) break;
    // The same, wrapped onto a second or third line.
    if (/^\s*On\b/.test(line)) {
      const wrote = [1, 2].find(n => /\bwrote:\s*$/.test(lines[i + n] || ''));
      const wrapped = wrote ? lines.slice(i + 1, i + wrote + 1) : [];
      if (wrote && wrapped.every(l => l.trim() && !/^\s*>/.test(l))) break;
    }
    if (/^\s*-{2,}\s*Original Message\s*-{2,}\s*$/i.test(line)) break;
    if (/^_{10,}\s*$/.test(line) && i + 1 < lines.length && /^From:/i.test(lines[i + 1])) break;
    // Outlook's block without the rule above it: "From:", then "Sent:" or
    // "Date:" (the names may be bold).
    if (/^\s*\*?From:/i.test(line) && /^\s*\*?(Sent|Date):/i.test(lines[i + 1] || '')) break;
    if (/^\s*>/.test(line)) continue;
    kept.push(line);
  }
  return kept.join('\n').replace(/\n{3,}/g, '\n\n').trim();
}

/**
 * The summary sent to someone joining a thread: entries are
 * { from, date, text } (date already formatted), oldest first. following:
 * whether they joined by replying "follow" rather than with a reply that
 * was passed on.
 */
function summaryText(entries, following) {
  const joined = following ? 'You\'re following this thread.'
    : 'You\'ve joined this thread by replying, and your reply has been passed on to the ' +
      'others in it.';
  const parts = [`${joined} Here are its messages so far, oldest first; you'll be sent ` +
    'each new reply. To leave the thread, reply "stop".\n'];
  for (const entry of entries) {
    parts.push(`----------\nFrom: ${entry.from}\nDate: ${entry.date}\n\n${entry.text.trim()}\n`);
  }
  return parts.join('\n');
}

/**
 * A thread's subject, with its tag: "[thread] Ride to the airport?",
 * without any "Re:" or "Fwd:" or earlier tag in front (including the
 * "[thread k7q3]" of earlier versions).
 */
function taggedSubject(subject) {
  let clean = String(subject || '').trim();
  for (;;) {
    const next = clean.replace(/^((re|fwd?|aw|sv|wg)\s*:\s*|\[thread(?:-[a-z]+)?(?: [a-z0-9]{4})?\]\s*)/i, '');
    if (next === clean) break;
    clean = next;
  }
  return `[thread] ${clean || '(no subject)'}`;
}

/**
 * Plain text as simple HTML: each paragraph (separated by a blank line) a
 * <p>, and the line breaks within it kept.
 */
function textToHtml(text) {
  const escape = t => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return String(text).replace(/\r\n/g, '\n').trim().split(/\n{2,}/)
    .map(p => `<p>${escape(p).replace(/\n/g, '<br>')}</p>`).join('\n');
}

/**
 * Plain text with the note put at the end, after everything in it,
 * quoted or forwarded messages included; at the top if atTop.
 */
function textWithNote(text, note, atTop) {
  const clean = String(note).trim();
  if (atTop) return `${clean}\n\n${text}`;
  const own = String(text).replace(/\r\n/g, '\n').replace(/\s+$/, '');
  return `${own}${own ? '\n\n' : ''}${clean}\n`;
}

/**
 * The thread a message belongs to, from what was found in it
 * ({ code, references }): by the code if it has one, otherwise by its
 * references; or null.
 * threads are thread objects (see threadFromRow); aliasAddress, the alias
 * it came to, must be the thread's.
 */
function threadForMessage(threads, found, aliasAddress) {
  const ofAlias = threads.filter(t => t.alias === aliasAddress);
  if (found.code) return ofAlias.find(t => t.code === found.code) || null;
  const refs = new Set((found.references || []).map(r => r.toLowerCase()));
  if (refs.size) {
    const byRef = ofAlias.find(t => t.messageIds.some(id => refs.has(id.toLowerCase())));
    if (byRef) return byRef;
  }
  return null;
}

/**
 * A thread from its row in the sheet (see THREAD_COLUMNS).
 */
function threadFromRow(cells) {
  const row = THREAD_COLUMNS.map((name, i) => (cells[i] === undefined ? '' : cells[i]));
  return {
    code: String(row[0]),
    alias: String(row[1]).toLowerCase(),
    subject: String(row[2]),
    started: row[3],
    initiator: String(row[4]).toLowerCase(),
    people: parsePeople(row[5]),
    messageIds: messageIdList(row[6]),
    lastMessage: row[7],
    status: String(row[8] || 'open'),
  };
}

/**
 * A thread's row for the sheet (see THREAD_COLUMNS).
 */
function threadToRow(thread) {
  const time = t => (t instanceof Date ? t.toISOString() : t);
  return [thread.code, thread.alias, thread.subject, time(thread.started), thread.initiator,
    formatPeople(thread.people), thread.messageIds.join('\n'), time(thread.lastMessage),
    thread.status];
}

/**
 * Text from UTF-8 bytes (invalid bytes become U+FFFD).
 */
function utf8Decode(bytes) {
  let out = '';
  for (let i = 0; i < bytes.length; i++) {
    const b = bytes[i] & 0xff;
    let code;
    let extra;
    if (b < 0x80) { out += String.fromCharCode(b); continue; }
    if (b >= 0xf0 && b < 0xf8) { code = b & 0x07; extra = 3; }
    else if (b >= 0xe0) { code = b & 0x0f; extra = 2; }
    else if (b >= 0xc0) { code = b & 0x1f; extra = 1; }
    else { out += '\ufffd'; continue; }
    let ok = i + extra < bytes.length;
    for (let k = 1; ok && k <= extra; k++) {
      const c = bytes[i + k] & 0xff;
      if ((c & 0xc0) !== 0x80) ok = false;
      else code = (code << 6) | (c & 0x3f);
    }
    if (!ok) { out += '\ufffd'; continue; }
    i += extra;
    out += String.fromCodePoint(code);
  }
  return out;
}

/**
 * Text's UTF-8 bytes.
 */
function utf8Encode(text) {
  const out = [];
  for (const ch of Array.from(String(text))) {
    const c = ch.codePointAt(0);
    if (c < 0x80) out.push(c);
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
    else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    else {
      out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63),
        0x80 | (c & 63));
    }
  }
  return out;
}
