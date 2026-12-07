## Nodes
- g1 | Kitchen Island | v1_o1, v3_o7, v4_o1 | provisional
- g2 | Lower Cabinets | v2_o5, v3_o5, v4_o7 | provisional
- g3 | Upper Cabinets | v2_o4, v3_o4, v4_o6 | provisional
- g4 | Floor | v2_o10, v3_o3, v4_o10 | provisional
- g5 | Wall | v2_o9, v3_o2, v4_o11 | provisional
- g6 | Ceiling | v2_o1, v3_o1 | provisional
- g7 | Door (Left) | v1_o6, v4_o12 | provisional
- g8 | Door (Right/Back) | v1_o7 | provisional
- g9 | Stool 1 | v2_o7, v3_o8 | provisional
- g10 | Stool 2 | v2_o8, v3_o9 | provisional
- g11 | Refrigerator | v3_o10 | provisional
- g26 | Light Fixture | v2_o2 | provisional
- g27 | Light Fixture | v2_o3 | provisional
- g28 | Pendant Light | v1_o8 | provisional
- g29 | Pendant Light | v1_o9 | provisional
- g30 | Pendant Light | v1_o10 | provisional
- g14 | Countertop (Island) | v1_o2 | provisional
- g15 | Countertop (Back) | v3_o6, v2_o6 | provisional
- g16 | Pumpkin/Fruit | v1_o3, v2_o13, v4_o3 | provisional
- g17 | Stove/Oven (White) | v4_o8 | provisional
- g18 | Range (Black/Stainless) | v3_o11 | provisional
- g19 | Shelving Unit | v3_o12 | provisional
- g20 | Cutting Board | v4_o2 | provisional
- g21 | Bowl | v2_o11 | provisional
- g22 | Bread | v4_o4 | provisional
- g23 | Container | v4_o5 | provisional
- g24 | Brown Object | v1_o4, v2_o12 | unresolved
- g25 | Rectangular Object | v1_o5 | unresolved

## Edges
- e1 | (g16, on, g14) | physical | provisional | observed | v1_r1 | none | Pumpkin is visible on the countertop.
- e2 | (g24, on, g14) | physical | unresolved | observed | v1_r2 | none | Brown object is visible on the countertop.
- e3 | (g25, on, g14) | physical | unresolved | observed | v1_r3 | none | Rectangular object is visible on the countertop.
- e4 | (g14, on, g1) | physical | provisional | observed | v1_r4 | none | The countertop is supported by the kitchen island.
- e5 | (g7, image_left_of, g8) | image_left_of | provisional | observed | v1_r5 | none | The left door is positioned to the left of the right door.
- e6 | (g1, closer_to_camera, g8) | closer_to_camera | provisional | observed | v1_r6 | none | The kitchen island is closer to the viewer than the back door.
- e7 | (g9, image_left_of, g10) | image_left_of | provisional | observed | v2_r1 | none | Stool 1 is positioned to the left of Stool 2.
- e8 | (g15, on, g2) | physical | provisional | observed | v2_r2 | none | The countertop is supported by the base cabinets.
- e9 | (g21, on, g15) | physical | provisional | observed | v2_r3 | none | The bowl is sitting on the countertop.
- e10 | (g9, on, g4) | physical | provisional | observed | v2_r4 | none | Stool 1 is standing on the floor.
- e11 | (g10, on, g4) | physical | provisional | observed | v2_r5 | none | Stool 2 is standing on the floor.
- e12 | (g15, closer_to_camera, g5) | closer_to_camera | provisional | observed | v2_r6 | none | The countertop is positioned in front of the back wall.
- e13 | (g9, image_left_of, g1) | image_left_of | provisional | observed | v3_r1 | none | Visual placement
- e14 | (g15, on, g2) | physical | provisional | observed | v3_r4 | none | Countertop surface resting on lower cabinets
- e15 | (g18, on, g15) | physical | provisional | observed | v3_r5 | none | Range placed on the back countertop
- e16 | (g9, on, g1) | physical | provisional | observed | v3_r6 | none | Stool placed at the island
- e17 | (g10, on, g1) | physical | provisional | observed | v3_r7 | none | Stool placed at the island
- e18 | (g19, on, g4) | physical | provisional | observed | v3_r8 | none | Shelving unit standing on the floor
- e19 | (g20, on, g1) | physical | provisional | observed | v4_r1 | none | Cutting board is situated on the kitchen island.
- e20 | (g16, on, g1) | physical | provisional | observed | v4_r2 | none | Red fruit is situated on the kitchen island.
- e21 | (g22, on, g1) | physical | provisional | observed | v4_r3 | none | Brown bread is situated on the kitchen island.
- e22 | (g23, on, g1) | physical | provisional | observed | v4_r4 | none | Dark container is situated on the kitchen island.
- e23 | (g17, on, g2) | physical | provisional | observed | v4_r5 | none | Stove/Oven is situated on the lower cabinets.
- e24 | (g1, on, g4) | physical | provisional | observed | v4_r6 | none | Kitchen island is situated on the floor.
- e25 | (g7, inside, g5) | physical | provisional | observed | v4_r7 | none | The door is set into the tan wall.

## Unresolved issues
- u1: Node correspondence; g24; v1_o4 vs v2_o12; The exact nature of the brown object is unclear.
- u2: Node correspondence; g25; v1_o5; The function or precise material of the rectangular object is unclear.
- u3: Ambiguity in Countertop; g15; v2_o6 vs v3_o6; Specific placement and color descriptions differ between views.
- u4: Missing object correspondence; v2_o14, v4_o9; No corresponding object found in other views.
- u5: Relation mapping; v3_r2, v3_r3; Local relations 'is right of' are not supported by the allowed predicates.

## Verification requests
- q1 | view_2 | v2_o12 | Is the brown object a piece of food or a decorative item?
- q2 | view_1 | v1_o5 | Is the rectangular object a serving tray or a piece of kitchen equipment?
- q3 | view_1 | - None | Is there a tiled backsplash visible on the back wall?
- q4 | view_3 | v3_o6 | What is the visible boundary and material of the countertop?