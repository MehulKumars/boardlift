// The light table: one big page, details on the right, filmstrip below.
import { $, $$, app, api, post, esc, clock, plural, bytes, icon, toast, fail, ask, dialog, saved, keep } from './kit.js';

const PDF = { paper: 'a4', per_page: 1, cover: true, contents: true, times: true, notes: true, search: true, quality: 'normal' };
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

