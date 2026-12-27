// Every problem, in words anyone understands: what happened, why, and what to do now.
// `do` lists the buttons, best one first. {x} is filled in from the problem's details.
export const PROBLEMS = {
  // ---- the file
  'unknown-format': {
    title: 'This file type can\'t be opened here',
    say: 'Web browsers can open MP4, MOV, MKV, WebM and a few others, but not this kind of file ({x}).',
    tip: 'Save or convert the video as MP4 and try again. The Windows app opens more kinds of files.',
    do: ['another', 'app'],
  },
  'not-really': {
    title: 'There\'s no video in this file',
    say: 'Its name ends in .{x}, but what\'s inside isn\'t a video that can be read. The download may have gone wrong.',
    tip: 'Check that it plays on this device. If it doesn\'t, download it again.',
    do: ['another'],
  },
  codec: {
    title: 'This browser can\'t play this video',
    say: 'The video is stored in a way ({x}) that this browser doesn\'t support. Nothing is wrong with your file.',
    tip: 'Try the newest Chrome or Edge, or convert the video to MP4 with H.264. The Windows app can open it as it is.',
    do: ['another', 'app'],
  },
  'no-video': {
    title: 'There\'s no picture in this file',
    say: 'It only has sound. Boardlift reads what is shown on the board, so it needs a video.',
    do: ['another'],
  },
  damaged: {
    title: 'This video is damaged or incomplete',
    say: 'Part of the file can\'t be read. That often happens when a download or a copy stopped halfway.',
    tip: 'Check that the video plays to the end on this device. If it doesn\'t, download or copy it again.',
    do: ['another', 'retry'],
  },
  'no-pictures': {
    title: 'No pictures could be read from this video',
    say: 'The file opens, but its pictures can\'t be shown by this browser.',
    tip: 'Try another browser, or save the video as MP4.',
    do: ['another', 'app'],
  },
  'empty-file': {
    title: 'This file is empty',
    say: 'It has a name but nothing inside. The download or copy probably never finished.',
    do: ['another'],
  },
  'not-video': {
    title: 'That isn\'t a video',
    say: 'Boardlift needs a video of the lecture. {x} is a different kind of file.',
    do: ['another'],
  },
  'too-short': {
    title: 'This video is too short',
    say: 'It\'s less than two seconds long, so there is no board to read yet.',
    do: ['another'],
  },
  'file-gone': {
    title: 'The video can\'t be reached any more',
    say: 'It was moved, renamed or changed, or the drive it\'s on was unplugged.',
    tip: 'Put it back or plug the drive in, then choose the video again. The part that was finished is kept.',
    do: ['another'],
  },
  // ---- the device
  memory: {
    title: 'This device ran out of memory',
    say: 'The lecture needs more memory than this browser can give it, even with smaller pictures.',
    tip: 'Close other tabs and apps and try again, or do the first part only. A computer or the Windows app can handle much longer lectures.',
    do: ['part', 'retry', 'app'],
  },
  'disk-full': {
    title: 'There isn\'t enough free space',
    say: 'Boardlift stores pictures on this device while it works and deletes them afterwards. There\'s no room left for them.',
    tip: 'Delete a few files or lectures you don\'t need, then try again. Private windows allow very little space: use a normal one.',
    do: ['retry', 'part'],
  },
  'old-browser': {
    title: 'This browser is too old for Boardlift',
    say: 'It\'s missing what Boardlift needs to read videos.',
    tip: 'Update it, or use Chrome 94, Edge 94, Safari 26 or Firefox 130 on a computer, or anything newer. On Android, use Chrome.',
    do: ['app'],
  },
  private: {
    title: 'Please use a normal window',
    say: 'This looks like a private window, or the browser is set to block storage. Boardlift needs a little storage to work.',
    tip: 'Open this page in a normal window and choose the video again.',
    do: ['reload', 'app'],
  },
  'needs-reload': {
    title: 'One moment, the page has to reload',
    say: 'Boardlift has to set something up the first time it\'s opened. After that, choose the video again.',
    do: ['reload'],
  },
  // ---- the connection
  offline: {
    title: 'You\'re not connected to the internet',
    say: 'Boardlift downloads its parts once, the first time. After that it works without a connection.',
    tip: 'Connect and try again. What has already arrived is kept.',
    do: ['retry', 'home'],
  },
  download: {
    title: 'The download didn\'t finish',
    say: 'Part of Boardlift couldn\'t be downloaded. The connection may be slow, or something is blocking it.',
    tip: 'Try again: what has already arrived is kept. On a school or office network, a filter may be in the way.',
    do: ['retry', 'home'],
  },
  'model-download': {
    title: 'The part that finds the teacher didn\'t arrive',
    say: 'Everything else is ready. You can try again, or make the pages with the teacher left in the picture.',
    do: ['retry', 'no-people'],
  },
  load: {
    title: 'Boardlift couldn\'t start',
    say: 'One of its parts didn\'t load. A browser extension or a network filter may be blocking it.',
    tip: 'Reload the page. If that doesn\'t help, switch off ad or script blockers for this page, or try another browser.',
    do: ['reload', 'app', 'report'],
  },
  // ---- the result
  'nothing-found': {
    title: 'We found no board in this video',
    say: 'Boardlift looks for slides or writing that fill the screen and stand still for a few seconds. It didn\'t see any here.',
    tip: 'A camera filming a real blackboard doesn\'t work yet. You can still pick moments yourself and save them as a PDF.',
    do: ['by-hand', 'another'],
  },
  'no-pages': {
    title: 'There are no pages to save',
    say: 'Every page is left out at the moment.',
    tip: 'Put at least one page back in, under "Left out".',
    do: ['back'],
  },
  busy: {
    title: 'Boardlift is already working in another tab',
    say: 'Two lectures at once would slow both down.',
    tip: 'Wait until the other one is finished, or stop it there.',
    do: ['retry', 'home'],
  },
  stuck: {
    title: 'Boardlift stopped answering',
    say: 'Nothing has happened for several minutes. The finished part is kept.',
    tip: 'Start it again and it carries on from there. If it stops at the same place, try the lighter way.',
    do: ['retry', 'lighter', 'report'],
  },
  crash: {
    title: 'Something went wrong in Boardlift',
    say: 'This is our mistake, not yours. Your video is unchanged, and it never left this device.',
    tip: 'Trying again often helps. The lighter way uses smaller pictures and leaves out the hardest steps.',
    do: ['retry', 'lighter', 'report'],
  },
  save: {
    title: 'The pages couldn\'t be kept in this browser',
    say: 'They\'re still here, but they\'ll be gone when you close the page.',
    tip: 'Save the PDF now.',
    do: ['back'],
  },
  gone: {
    title: 'These pages aren\'t on this device any more',
    say: 'Browsers sometimes delete stored data to free up space, or when browsing data is cleared.',
    do: ['home'],
  },
};

export const BUTTONS = {
  another: 'Choose another video', retry: 'Try again', app: 'Get the Windows app', part: 'Do the first 20 minutes', reload: 'Reload the page',
  'no-people': 'Leave the teacher in', 'by-hand': 'Pick moments myself', lighter: 'Try the lighter way', home: 'Back to the start', back: 'Back to the pages', report: 'Tell us about it',
};

export const STAGES = {
  download: 'Opening the video', read: 'Watching the lecture', model: 'Getting ready to find the teacher', slides: 'Finding the boards', clean: 'Cleaning up each board', match: 'Matching boards that come back',
  stitch: 'Putting the pages together', recover: 'Looking for words that were covered', erased: 'Looking for notes that were wiped off', finish: 'Naming the pages',
};
export const stageName = (s, people) => (s === 'clean' && people ? 'Taking the teacher out' : STAGES[s] || 'Working');

export function describe(code, detail = '') {
  const p = PROBLEMS[code] || PROBLEMS.crash;
  const x = String(detail || '').split('\n')[0].slice(0, 60) || 'unknown';
  return { ...p, say: p.say.replace('({x})', detail ? `(${x})` : '').replace('{x}', x).replace(/\s+([.,])(?=\s|$)/g, '$1') };
}
