# How this example was actually made

These are the real prompts, in order, typed into Claude Code on 3 and 4 December 2026, in between other work. Attachments are named in brackets and the pictures are in this folder. We left out the housekeeping messages ("continue", "my usage limit reset") and one unrelated request.

**What we held back.** This is our own office. The 3D model, the DXF and the materials list cover one wing of the floor, cut out of the full scene with `tools/redact.py`. The whole floor appears only as the page we drew on in step 5, cropped to the plan, with the labels in one room taken off. The landlord's plan appears only as a crop around the shared core and the closet, in steps 8 and 10. Nothing here names the building or says how the space is secured. Words cut from a prompt show as […]; a word we replaced is in [square brackets]. Everything else is as typed.

## Part 1: scan to 3D

**1.** Finding the file.

> Can you see a 3d lidar scan file in my downloads somewhere?

**2.** The scan, straight off the phone: the free Polycam app, exported as GLB. Claude read the mesh, squared it up, drew a measured plan and fitted the room list into it as test-fit A. The pictures here are the wing only → `01-scan-topdown.png`, `02-measured-plan.png`, `04-test-fit-a.png`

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

**3.** The napkin sketch: Claude's plan, printed to PDF and marked up. Two corners of the same page: the wing → `03-napkin-sketch.png`, and the boardroom at the far end of the floor, room H → `03b-napkin-boardroom.png`

> [markup.pdf]
> I was thinking more like this. Does it work?

Claude drew the sketch to scale as test-fit B and answered: "it works, and it beats my Test-fit A on most counts. The boardroom is the one part that doesn't fit." Room H is 4.25 × 7.28 m, so a 5.6 × 1.2 m table seats 16. Getting to 20 means four more chairs against the wall.

**4.** The brief that set the rules for every revision after it.

> 4 chairs along the wall is fine to hit 20. The boardroom is already built as is and we would keep that room where it is. The goal is not to rebuild existing rooms. cheap cheap!

What came back: the boardroom kept as built, 16 at the table and 4 on the wall → `05b-boardroom-kept.png`, and test-fit B redrawn to keep every existing room, with new walls only in the open middle → `05-test-fit-b-cheap.png`

**5.** Second markup, in pink, green and blue pen, drawn over test-fit B. This is the real page, cropped to the plan, with the labels in the room at the top taken off → `06-markup-pen.png`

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

## Part 2: will it fit?

**8.** The landlord's leasing plan: a low-res picture of the whole floor with no dimensions on it, one room circled. Here it is cropped around the shared core → `13-landlord-plan-circled.png`. The answer → `10-washroom-fit-v1.png`

> [image]
> take this floor plan and extrapolate over the area I've circled if we have enough room to put a stacking washer and dryer and a shower stall in there. do the math from our space drawing to figure out how big it is, then determine the answer.

How it got a size from a picture with no dimensions: Claude matched walls it had measured in the scan to the same walls on the plan, which comes to about 18 pixels per metre, and scaled the closet from there. We checked that scale again for this write-up. Our suite's long wall is 29.60 m in the scan and 547 px on the plan (18.5 px/m). The short wall is 7.28 m and 127 px (17.4 px/m). A doorway on the plan comes out at about 16 px, roughly 0.9 m, which is a standard 36" door, so the scale holds. One pixel is about 5.5 cm, which is why every answer here carries ±0.1 m.

**9.** → `11-washroom-fit-v2.png`

> we can make a custom shower shape. it can go along the back wall so the washer dryer can be a full size stack where it is. Would that work? Long and narrower is probably fine?

**10.** Boxes drawn on the same plan → `14-closet-boxes.png`. The answer → `12-janitor-closet-fit.png` (spec: `../fit/janitor-closet.json`)

> [image]
> what about if it was the room directly beside, which is currently a janitor closet? But how about something like this where we steal a bit of space from the adjacent closet?

Every fit answer was given to about ±0.1 m, and with the same advice: tape-measure before you buy or build anything.

The narration in the demo reel is AI-generated. The prompts, the pictures and the answers are the real ones.
