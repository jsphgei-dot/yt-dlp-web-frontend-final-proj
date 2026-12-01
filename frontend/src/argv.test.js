import assert from 'node:assert/strict';
import test from 'node:test';
import { DEFAULT_CONTROLS, build, parse, quote, splitArgs } from './argv.js';

test('build then parse returns the same controls', () => {
  const controls = { ...DEFAULT_CONTROLS, removeText: ['Official Video', 'a.b'], separators: [' - ', '|'], parts: ['skip', 'artist', 'title'], album: 'Hits: 100%' };
  const { controls: parsed, advanced } = parse(build(controls, ['--sleep-interval', '2']));
  assert.deepEqual(parsed, controls);
  assert.deepEqual(advanced, ['--sleep-interval', '2']);
});

test('video type round trips', () => {
  const controls = { ...DEFAULT_CONTROLS, type: 'video', folder: 'title' };
  assert.equal(parse(build(controls)).controls.type, 'video');
});

test('unrecognised rules and templates stay in advanced', () => {
  const argv = ['--parse-metadata', 'title:(?P<track>.+)', '-o', '%(id)s.%(ext)s', '--replace-in-metadata', 'title', String.raw`\s*foo.*`, ''];
  const { controls, advanced } = parse(argv);
  assert.deepEqual(advanced, argv);
  assert.equal(controls.folder, null);
  assert.deepEqual(controls.removeText, []);
});

test('quote and split are inverses', () => {
  const tokens = ['--sleep-interval', '2', '', "it's", 'a b', String.raw`\s*(x)`, '%(title)s.%(ext)s'];
  assert.deepEqual(splitArgs(tokens.map(quote).join(' ')), tokens);
  assert.deepEqual(splitArgs(String.raw`"a \"b\"" c\ d`), ['a "b"', 'c d']);
  assert.throws(() => splitArgs("'open"));
});
