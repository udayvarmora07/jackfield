# Placeholder

Grey blocks that hold the shape of rows and panels while the app is still looking at folders.

`sm-skel` blocks in `raise` with a `line-subtle` edge, sized like the text they stand for (a name 70–140px wide, a status 90px, numbers 24px), radius 6px. Rows keep their real grid and height so nothing jumps when the content arrives. Wrap the group in `role="status"` with a plain label ("Looking for your agents"). No shimmer or pulse: the app is calm, and a still placeholder is enough. Show placeholders only after about 300ms, so fast loads never flash.
