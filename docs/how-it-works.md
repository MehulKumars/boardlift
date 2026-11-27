# How Boardlift works

A lecture video shows the same board thousands of times: half written, zoomed in, scrolled, with someone's head in the way. Boardlift collects all of those views and puts the one complete board back together. The steps below are the stages you see in the app.

## 1. Read the video

Only keyframes are decoded, one every few seconds, which is about 50 times faster than decoding every frame. Videos with rare keyframes fall back to a full decode. A small grey copy of each sample stays in memory. The full frame goes to disk only if something changed. Black bars around the picture are cut off while decoding, so no later stage sees them.

