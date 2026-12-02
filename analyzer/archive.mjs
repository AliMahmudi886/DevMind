import { readFileSync, statSync } from "node:fs";
import { gunzipSync } from "node:zlib";

export const MAX_ARCHIVE = 10 * 1024 ** 2;
const MAX_TAR = 32 * 1024 ** 2;
const MAX_FILE = 1024 ** 2;
const MAX_ENTRIES = 5_000;
const BLOCK = 512;
const excludedNames = new Set([".git", "node_modules", "dist", "coverage", ".next"]);
const utf8 = new TextDecoder("utf-8", { fatal: true });

function octal(bytes) {
  const value = bytes.toString("ascii").replace(/\0.*$/, "").trim();
  if (!/^[0-7]+$/.test(value)) throw new Error("Invalid archive number");
  return Number.parseInt(value, 8);
}

function field(bytes) {
  const end = bytes.indexOf(0);
  return utf8.decode(bytes.subarray(0, end === -1 ? bytes.length : end));
}

function metadata(bytes) {
  const values = new Map();
  for (let cursor = 0; cursor < bytes.length;) {
    const space = bytes.indexOf(32, cursor);
    if (space <= cursor || space - cursor > 6) throw new Error("Invalid archive metadata");
    const length = Number(bytes.toString("ascii", cursor, space));
    if (!Number.isSafeInteger(length) || length <= space - cursor + 2
        || cursor + length > bytes.length || bytes[cursor + length - 1] !== 10) throw new Error("Invalid archive metadata");
    const value = utf8.decode(bytes.subarray(space + 1, cursor + length - 1));
    const at = value.indexOf("=");
    const key = value.slice(0, at);
    if (at < 1 || values.has(key) || !["path", "comment", "mtime", "atime", "ctime", "uid", "gid", "uname", "gname", "charset", "hdrcharset"].includes(key)) {
      throw new Error("Unsupported archive metadata");
    }
    values.set(key, value.slice(at + 1));
    cursor += length;
  }
  return values;
}

function segments(value, directory) {
  const name = directory ? value.replace(/\/$/, "") : value;
  const parts = name.split("/");
  if (!name || name.length > 450 || parts.some(part => !part || part === "." || part === ".."
      || /[\\:\x00-\x1f\x7f]/u.test(part))) throw new Error("Unsafe archive path");
  return parts;
}

export function readArchive(payload, commit) {
  if (!Buffer.isBuffer(payload) || payload.length > MAX_ARCHIVE) throw new Error("Archive is too large");
  const tar = gunzipSync(payload, { maxOutputLength: MAX_TAR });
  const files = new Map(), excluded = new Set(), kinds = new Map(), spelled = new Map(), entries = new Set();
  let root = "", prefixOverride = null, count = 0;
  for (let offset = 0; offset + BLOCK <= tar.length;) {
    const header = tar.subarray(offset, offset + BLOCK);
    if (header.every(byte => byte === 0)) {
      if (prefixOverride !== null || !root || tar.length - offset < 2 * BLOCK || !tar.subarray(offset).every(byte => byte === 0)) {
        throw new Error("Invalid archive trailer");
      }
      return { files, excluded: [...excluded].sort() };
    }
    const checksum = header.reduce((sum, byte, index) => sum + (index >= 148 && index < 156 ? 32 : byte), 0);
    if (octal(header.subarray(148, 156)) !== checksum || !["ustar", "ustar "].includes(field(header.subarray(257, 263)))) {
      throw new Error("Invalid archive header");
    }
    const type = header[156];
    const size = octal(header.subarray(124, 136));
    const start = offset + BLOCK;
    offset = start + Math.ceil(size / BLOCK) * BLOCK;
    if (++count > MAX_ENTRIES || offset > tar.length || size > MAX_FILE) throw new Error("Archive exceeds policy");
    const bytes = tar.subarray(start, start + size);
    if (type === 103 || type === 120) {
      if (size > 8_192 || prefixOverride !== null) throw new Error("Invalid archive metadata sequence");
      const values = metadata(bytes);
      if (type === 103 && (values.has("path") || (values.has("comment") && values.get("comment") !== commit))) {
        throw new Error("Archive does not match the requested commit");
      }
      if (type === 120) prefixOverride = values.get("path") ?? "";
      continue;
    }
    const directory = type === 53;
    if ((!directory && type !== 48 && type !== 0) || (directory && size !== 0)) {
      throw new Error("Only regular files and directories are supported");
    }
    const prefix = field(header.subarray(345, 500));
    const name = field(header.subarray(0, 100));
    const parts = segments(prefixOverride || [prefix, name].filter(Boolean).join("/"), directory);
    prefixOverride = null;
    root ||= parts[0];
    if (root !== parts.shift()) throw new Error("Archive has multiple roots");
    if (parts.length === 0) {
      if (!directory || entries.has("")) throw new Error("Invalid archive root");
      entries.add("");
      continue;
    }
    const relative = parts.join("/");
    const entry = relative.toLowerCase();
    if (entries.has(entry)) throw new Error("Duplicate archive entry");
    entries.add(entry);
    for (let index = 1; index <= parts.length; index++) {
      const current = parts.slice(0, index).join("/");
      const key = current.toLowerCase();
      const kind = index < parts.length || directory ? "directory" : "file";
      if ((kinds.has(key) && kinds.get(key) !== kind) || (spelled.has(key) && spelled.get(key) !== current)) {
        throw new Error("Conflicting archive paths");
      }
      kinds.set(key, kind);
      spelled.set(key, current);
    }
    const skip = parts.findIndex(part => excludedNames.has(part));
    if (skip !== -1) excluded.add(parts.slice(0, skip + 1).join("/"));
    else if (!directory) files.set(relative, bytes);
  }
  throw new Error("Missing archive trailer");
}

export function analyzeArchive(filename, commit) {
  if (!/^[a-f0-9]{40}$/.test(commit) || statSync(filename).size > MAX_ARCHIVE) throw new Error("Invalid archive request");
  return readArchive(readFileSync(filename), commit);
}
