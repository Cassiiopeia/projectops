// Shared filesystem utilities (byte copy that keeps LF). Text is copied as is to keep the original line endings.
import {
  copyFileSync as copyFileBytes, existsSync, lstatSync, readFileSync, readlinkSync, symlinkSync,
  writeFileSync, mkdirSync, readdirSync, rmSync, renameSync,
} from "node:fs";
import { dirname, join } from "node:path";

export const exists = (p) => existsSync(p);
export const readText = (p) => readFileSync(p, "utf8");

// Text of a user's file and the encoding to write it back with. UTF-16 by its byte order mark, else UTF-8, else
// latin1: one character per byte, so an unknown code page (cp949) survives a rewrite byte for byte.
export function readUserText(p) {
  const bytes = readFileSync(p);
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return { text: bytes.toString("utf16le"), encoding: "utf16le" };
  try {
    return { text: new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes), encoding: "utf8" };
  } catch {
    return { text: bytes.toString("latin1"), encoding: "latin1" };
  }
}

export function writeText(p, s) {
  mkdirSync(dirname(p), { recursive: true });
  writeFileSync(p, s);
}

// <file>.bak, freed for a new backup: an older one moves to .bak.N, so no backup is ever overwritten
export function reserveBackupPath(file) {
  const backup = `${file}.bak`;
  if (existsSync(backup)) {
    let number = 1;
    while (existsSync(`${backup}.${number}`)) number++;
    renameSync(backup, `${backup}.${number}`);
  }
  return backup;
}

// Copy a single file (creates parent directories, byte for byte)
export function copyFileSync(src, dst) {
  mkdirSync(dirname(dst), { recursive: true });
  copyFileBytes(src, dst);
}

// Recursive copy of files, folders and symlinks. Avoids the built-in fs recursive copy (cp-sync):
// on Windows with Node 22+, a non-ASCII (e.g. Korean) path kills the process with no message.
export function copyPathSync(src, dst, filter) {
  if (filter && !filter(src)) return;
  const stat = lstatSync(src);
  if (stat.isSymbolicLink()) {
    rmSync(dst, { force: true });
    symlinkSync(readlinkSync(src), dst);
  } else if (stat.isDirectory()) {
    mkdirSync(dst, { recursive: true });
    for (const name of readdirSync(src)) copyPathSync(join(src, name), join(dst, name), filter);
  } else if (stat.isFile()) {
    // sockets and pipes (a tool daemon inside the checkout) cannot be copied
    copyFileSync(src, dst);
  }
}

// Recursive directory copy (contents go under dst)
export function copyDirSync(src, dst, { filter } = {}) {
  mkdirSync(dst, { recursive: true });
  copyPathSync(src, dst, filter);
}

// Delete a file/folder (harmless if missing)
export function remove(p) {
  rmSync(p, { recursive: true, force: true });
}

// Names of .yaml/.yml files directly under a directory. Subfolders excluded.
// Sort: group by extension first (.yaml before .yml), alphabetical within each group.
// (Iteration order sets the key order of the version.yml deploy block — keeps output byte-identical to existing installs)
export function listYamlFiles(dir) {
  if (!existsSync(dir)) return [];
  const names = readdirSync(dir, { withFileTypes: true })
    .filter((e) => e.isFile() && /\.(ya?ml)$/.test(e.name))
    .map((e) => e.name);
  const yaml = names.filter((n) => n.endsWith(".yaml")).sort();
  const yml = names.filter((n) => n.endsWith(".yml")).sort();
  return [...yaml, ...yml];
}

// A file of ours that people edit, as Windows editors save it: UTF-16 (PowerShell 5.1 redirection), a UTF-8 byte order
// mark, or the Korean code page. Returned without the mark, to be written back as plain UTF-8
export function readEditedText(p) {
  const bytes = readFileSync(p);
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return bytes.toString("utf16le").slice(1);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("euc-kr").decode(bytes);
  }
}
