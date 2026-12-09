# How this example was actually made

These are the real prompts, in order, typed into Claude Code over two days (3 and 4 December 2026). Attachments are named in brackets and the pictures are in this folder. We left out the housekeeping messages ("continue", "my usage limit reset") and one unrelated request.

**What we held back.** This is our own office, so the public example is one wing of the floor, cut out of the full scene with `tools/redact.py`. The whole-floor plan, the markups outside the wing and the building's own drawings stay private, and so does anything that says where we are or how the space is secured. Words cut from a prompt show as […]; a word we replaced is in [square brackets]. Everything else is as typed.

## Day 1: scan to 3D

**1.** Finding the file.

> Can you see a 3d lidar scan file in my downloads somewhere?

**2.** The scan, straight off the phone: the free Polycam app, exported as GLB. Claude read the mesh, squared it up and drew a measured plan. The pictures here are the wing only → `01-scan-topdown.png`, `02-measured-plan.png`

> [scan.glb]
> I just moved it from my phone.
>
> This is a scan of a […] office space […] I am thinking about moving up to. […] I think we use our space poorly right now. […]
>
> I want you to generate a top view floor plan out of this to start that I can provide some direction on for what I'm wanting to do for layout. I want to make the following rooms out of the existing if possible:
>
> * Boardroom - 20 seats
> * [Private] Office - 1 desk
> * HR Office - 1 desk
> * Finance Office - 1 desk
> * Growth Office - 1 desk
> * Huddle Room - 8 seats
> * Ops Office - 4 desks
>
> […]

**3.** The napkin sketch: Claude's plan, printed to PDF and scribbled on. This is the wing's corner of it → `03-napkin-sketch.png`. What came back → `04-test-fit-a.png`

> [markup.pdf]
> I was thinking more like this. Does it work?

**4.** The brief that set the rules for every revision after it.

> 4 chairs along the wall is fine to hit 20. The boardroom is already built as is and we would keep that room where it is. The goal is not to rebuild existing rooms. cheap cheap!

What came back → `05-test-fit-b-cheap.png`

**5.** Second markup, in pink, green and blue pen. This is the real page; the plan under the ink is blurred because it's the whole floor → `06-markup-pen.png`

> [markup.pdf]
> can you make sense of this?

**6.** Final markup, a photo of the screen with red and blue lines, cropped to the wing → `07-markup-red-blue.png`. The settled plan → `08-test-fit-b-final.png`, and the 3D model that came out of it → `09-3d-first-render.png`

> [image]
> I think I am settled on this. red lines is delete wall. blue is door.
>
> can you render this out in 3d now?

**7.** Furnishing it → the walkthrough in `../out/walkthrough.html`

> Ok pretty impressive overall! I want to make huddle soundproof as a build note.
>
> […]
>
> I want a small bistro table in the kitchenette
>
> […]
>
> I envision the ops room to have 4 desks along the windows, a tv on one of the walls, and a small meeting table under the tv
>
> […] we make the spare a small gym with a simple bench, dumbbell rack, chin up bar, mirror on the wall, water cooler, plant.
>
> give each office a plant

## Day 2: will it fit?

**8.** A drawing of the shared core, with one room circled (not published: it identifies the building) → `10-washroom-fit-v1.png`

> [image]
> take this floor plan and extrapolate over the area I've circled if we have enough room to put a stacking washer and dryer and a shower stall in there. do the math from our space drawing to figure out how big it is, then determine the answer.

**9.** → `11-washroom-fit-v2.png`

> we can make a custom shower shape. it can go along the back wall so the washer dryer can be a full size stack where it is. Would that work? Long and narrower is probably fine?

**10.** Boxes drawn on the same drawing (not published) → `12-janitor-closet-fit.png` (spec: `../fit/janitor-closet.json`)

> [image]
> what about if it was the room directly beside, which is currently a janitor closet? But how about something like this where we steal a bit of space from the adjacent closet?

Every fit answer was given to about ±0.1 m, and with the same advice: tape-measure before you buy or build anything.
