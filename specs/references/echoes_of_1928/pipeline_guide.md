# **Echoes of 1928 — 2D to 3D Character Pipeline Guide**

Production Specification & Ingestion Standard (Doc ID: 002\_echoes\_of\_1928)

# **1\. Pipeline Overview & 3D Conversion Constraints**

This document details the character conversion pipeline from 2D concept turnarounds to simulation-ready, textured 3D assets for the cinematic production *Echoes of 1928*.

* **Target DCC & Reconstruction Stack:** Meshy, Tripo, Hunyuan3D, Blender Rigify, Mixamo, OpenUSD, and Cycles AgX rendering engine.  
* **Neutral A-Pose Geometry:** All source 2D turnaround orthographics must enforce a standard A-pose: arms angled precisely 30° to 40° from the torso centerline, palms facing downward/inward, fingers naturally relaxed with explicit negative space between digits, and feet planted shoulder-width apart. This prevents geometry fusion at the axillary (armpit) and interdigital regions during neural point cloud and signed distance field (SDF) meshing.  
* **Studio Ingestion Lighting & Neutral Backdrop:** Turnarounds must utilize an untextured, flat 50% neutral grey backdrop (`#808080`) under omnidirectional, diffuse key-fill studio lighting. Sharp cinematic or hard noir cast shadows must be avoided; baked directional illumination pollutes base albedo maps and destabilizes PBR material extraction.  
* **Manifold Silhouette Discipline:** Characters must present clean, closed-form silhouettes. Outer garments such as trench coats and waistcoats must feature structured hems and securely tucked sleeves. Free-floating capes, non-manifold sheer veils, and floor-sweeping fabric trains are prohibited to ensure watertight mesh extraction.

# **2\. Global Style Lock (Shared Across All 5 Characters)**

* **Cinematic Aesthetic Target:** Stylized-realistic prestige 3D animation matching the visual hierarchy of *Arcane*, *Spider-Man: Into the Spider-Verse*, and *Love, Death & Robots*. The aesthetic requires expressive, plane-broken facial sculpts, grounded anatomy, weighted structural folds, and micro-detailed PBR-ready textile weaves. Smooth cartoony simplifications and high-gloss plastic finishes are strictly out of specification.  
* **Temporal Palette System:**  
  * **Present Day (`hypno_study_present`):** Dominant deep charcoal, warm mahogany brown, desaturated vintage wool/tweed, patinated brushed brass, and subtle emerald-green velvet accents.  
  * **1928 Noir (`noir_street_1928` & `manor_1928_estate`):** Wet reflective slate grey, midnight navy, oxblood burgundy leather, tarnished gold trim, ivory silk lining, and Art-Deco geometric structural accents.

# **3\. Character Bible & Turnaround Prompts**

## **1\. Dr. Arthur Crane**

* **Asset ID:** `dr_arthur_crane`  
* **Target Metric Height:** 1.82 m  
* **First Appearance:** Scene 1 (`m01_sh_010`)  
* **Role:** Consulting hypnotherapist and clinical psychoanalyst. Methodical, observant, restrained.  
* **Silhouette & Wardrobe:** Tailored charcoal three-piece wool suit, matching tailored vest, high-collared white cotton shirt, silk knit tie, horn-rimmed round spectacles, pocket watch chain looped to vest button, polished Oxford dress shoes.

```
character model sheet turnaround, Dr. Arthur Crane, early 50s distinguished psychoanalyst, sharp analytical eyes, neatly trimmed silver-streaked hair, clean-shaven jawline. Wearing a tailored 1920s charcoal wool three-piece suit, matching waistcoat, high-collar dress shirt, muted silk knit tie, round tortoiseshell spectacles, pocket-watch Albert chain across vest. Neutral A-pose, arms 35 degrees from torso, fingers separated, front view, side view, back view, 3/4 view, orthographic character sheet, consistent proportions, Arcane and Love Death and Robots prestige stylized 3D animation style, visible structural fabric folds, subtle PBR surface detail, flat neutral 50% grey background, even diffuse studio lighting, no hard cast shadows, watertight clean geometry silhouette.
```

## **2\. Julian Vance**

* **Asset ID:** `julian_vance`  
* **Target Metric Height:** 1.80 m  
* **First Appearance:** Scene 1 (`m01_sh_010`)  
* **Role:** Distressed client undergoing hypnotic regression; heir carrying unresolved trauma.  
* **Silhouette & Wardrobe:** Relaxed-fit tobacco brown tweed trousers, unbuttoned matching tailored tweed jacket over a cream linen shirt with a loosened collar, dark leather dress shoes, visible vintage steel wristwatch on leather strap.

```
character model sheet turnaround, Julian Vance, late 20s brooding aristocrat, tired expressive eyes with dark circles, slightly disheveled wavy dark brown hair. Wearing a 1920s unbuttoned tobacco brown tweed sport coat, matching tweed trousers, cream textured linen dress shirt slightly open at collar, brown leather dress shoes, leather-band vintage watch on left wrist. Neutral A-pose, arms 35 degrees from torso, fingers slightly spread, front view, side view, back view, 3/4 view, orthographic character sheet, prestige stylized realistic 3D animation aesthetic, crisp garment wrinkles, rich tweed micro-texture, flat neutral 50% grey background, soft balanced studio illumination, no dramatic key lights, clean silhouette without overlapping loose straps.
```

## **3\. Clara Voss**

* **Asset ID:** `clara_voss`  
* **Target Metric Height:** 1.68 m  
* **First Appearance:** Scene 3 (`m03_sh_010`), voice motif presence in Scenes 1–2  
* **Role:** Mysterious 1928 cabaret singer and focal subject of regression.  
* **Silhouette & Wardrobe:** Drop-waist midnight navy silk evening gown with geometric Art-Deco beaded trim, structural ivory silk sash across hip, structured short faux-fur shoulder stole pinned securely at chest, pointed T-strap heels, finger-wave bob hairstyle, delicate geometric silver locket.

```
character model sheet turnaround, Clara Voss, late 20s charismatic 1928 chanteuse, sharp sculpted cheekbones, deep set enigmatic eyes, precise dark finger-wave bob haircut. Wearing a structured drop-waist midnight-navy silk cocktail gown, geometric Art Deco ivory and tarnished silver beadwork trims, compact fitted faux-fur wrap pinned symmetrically at collar, silver Art Deco pendant necklace, vintage leather T-strap heeled shoes. Neutral A-pose, arms 35 degrees from body, fingers spaced, front view, side view, back view, 3/4 view, orthographic model sheet, stylized cinematic 3D realism, rich silk and velvet surface properties, flat 50% grey backdrop, shadowless soft studio lighting, clean closed manifold shapes.
```

## **4\. Thomas Hale**

* **Asset ID:** `thomas_hale`  
* **Target Metric Height:** 1.83 m  
* **First Appearance:** Scene 4 (`m04_sh_010`)  
* **Role:** Industrialist magnate; decisive, authoritative, twin brother to Victor.  
* **Silhouette & Wardrobe:** Heavy midnight navy double-breasted wool overcoat with crisp notched lapels, dark slate pinstripe suit, starched wing-collar shirt, silk cravat, structured leather oxfords, clean-shaven square jaw, manicured slicked-back undercut.

```
character model sheet turnaround, Thomas Hale, early 30s commanding industrialist, stern authoritative gaze, slicked-back dark pomade hair, square strong jaw. Wearing a tailored double-breasted midnight navy wool overcoat, crisp notched lapels, dark pinstripe tailored trousers, high starched wing-collar, formal cravat, polished black leather boots. Neutral A-pose, arms relaxed at 35 degrees, fingers spaced clearly, front view, side view, back view, 3/4 view, character turnaround orthographic sheet, Arcane tier stylized cinematic quality, sharp cloth silhouette, deep wool weave textures, flat 50% neutral grey background, diffused ambient illumination, closed-form garment hem.
```

## **5\. Victor Hale**

* **Asset ID:** `victor_hale`  
* **Target Metric Height:** 1.83 m  
* **First Appearance:** Scene 5 (`m05_sh_010`)  
* **Role:** Reclusive, obsessive inventor; identical twin to Thomas Hale with marked psychological strain.  
* **Silhouette & Wardrobe:** Identical bone structure and height to Thomas Hale. Wears an oxblood burgundy wool vest over an ivory work shirt with rolled-up cuffs, dark grey work trousers held by leather suspenders, scuffed leather boots. Tired posture, slight stubble, loosened silk tie.

```
character model sheet turnaround, Victor Hale, early 30s reclusive inventor, identical facial structure to Thomas Hale but showing intense fatigue, hollow cheeks, slight dark beard stubble, unruly dark hair strands. Wearing an oxblood burgundy structured wool waistcoat over an ivory linen dress shirt, buttoned suspenders holding pressed charcoal wool work trousers, unknotted dark tie, scuffed lace-up leather boots. Neutral A-pose, arms 35 degrees from hips, fingers spread, front view, side view, back view, 3/4 view, orthographic production sheet, 1:1 facial parity with Thomas Hale turnaround sheet, prestige stylized 3D animated cinema fidelity, neutral 50% grey background, even fill light, watertight edges.
```

# **4\. Pre-Flight 3D Topology & Rigging Audit**

## **Technical Ingestion Risks**

* **Sheet Cropping vs. Multiview Reconstruction:** Automated 3D mesh engines (Meshy, Tripo, Hunyuan3D) generate degraded topology when exposed to raw multi-view turnaround sheets simultaneously. Extract a high-resolution, uncropped frontal or 3/4 orthographic plate for initial automated volumetric extraction. Utilize full 4-view sheets strictly as image planes inside Blender for manual retopology, proportional tuning, and texture reprojection.  
* **Layered Garments & Trench Flaps:** Open coat tails, loose vests, and lapels risk fusing to trousers and pelvis geometry during depth extraction. Separate interior garments and exterior coats into distinct sub-meshes prior to rigging to prevent weight-paint bleeding during hip flexion.  
* **Hard-Surface Micro-Accessories:** Eyeglasses, pocket-watch chains, collar pins, and lockets must be detached from base organic meshes. Retain them as rigid hard-surface sub-objects parented directly to respective bones (e.g., `head_bone`, `torso_bone`, `wrist_L_bone`).  
* **Digit Topology Integrity:** Ensure interdigital spacing is preserved during retopology. Fingers require a minimum of three radial loop spans per phalanx joint to avoid volume collapse during Mixamo and Rigify armature binding.

## **Character Risk Mitigation Matrix**

| Character Asset ID | Primary 3D / Rigging Risk | Suggested Technical Fix |
| :---- | :---- | :---- |
| `dr_arthur_crane` | Spectacles and watch chain fusing to facial mesh and vest albedo. | Strip accessories from base generation prompt; manually model rigid props and parent to armature. |
| `julian_vance` | Open tweed jacket flaps merging into shirt and pelvic deforming loops. | Slice jacket hem into separate geometry layer with dedicated cloth collision cage or manual bone chain. |
| `clara_voss` | Drop-waist dress hem causing knee constraint collisions; stole mesh binding to upper arm clavicle. | Retopologize skirt with generous quad rings; isolate shoulder stole as independent pinned geo. |
| `thomas_hale` | Heavy double-breasted overcoat bounding box clamping legs together in auto-skinning. | Split overcoat back-slit into separate panels; apply custom bone drivers for coat skirt clearance. |
| `victor_hale` | Facial structural drift breaking visual twin continuity with Thomas Hale. | Retain Thomas Hale base head sculpt; duplicate head mesh, apply localized blendshape morphs for fatigue/stubble. |

# **5\. Studio Import & OpenUSD Handoff**

## **Project Directory Structure**

Store incoming converted raw 3D assets in standardized project paths:

```
assets/
└── characters/
    ├── dr_arthur_crane/
    │   └── source.glb
    ├── julian_vance/
    │   └── source.glb
    ├── clara_voss/
    │   └── source.glb
    ├── thomas_hale/
    │   └── source.glb
    └── victor_hale/
        └── source.glb
```

## **USD Assembly & Re-Render Workflow**

* **USD Pipeline Ingestion:** Execute standard CLI processing via `studio/assets/import_to_usd.py` to convert and package raw source files (`.glb`, `.fbx`, or `.blend`) into versioned, production-ready OpenUSD structures:  
  `assets/characters/<character_id>/v001/<character_id>.usda`  
* **Metric Scale Verification:** Clamp root transform nodes to real-world metric scales (1.68 m for Clara Voss; 1.80 m for Julian Vance; 1.82 m for Dr. Crane; 1.83 m for Thomas and Victor Hale).  
* **Set Dresser Constraint Placement:**  
  * Snap Julian Vance (`julian_vance`) directly into the primary leather reclining armchair within `hypno_study_present`.  
  * Position Dr. Arthur Crane (`dr_arthur_crane`) behind the mahogany executive consultation desk.  
* **Non-Destructive Composite Re-Rendering:** Re-render strictly character visual passes (`char_beauty`, `char_matte`, `char_shadow`) inside Blender Cycles AgX. Locked cinematic environment lighting, procedural camera projection blockings, master MusicGen orchestral cues, and Qwen3-TTS stem audio remain frozen in the edit timeline.

# **6\. Included Reference Assets in This Drive Folder**

The following reference turnarounds are co-located in the directory and serve as the ground truth for texturing, facial planes, and proportions:

* `dr_arthur_crane_turnaround.jpg`  
* `julian_vance_turnaround.jpg`  
* `clara_voss_turnaround.jpg`  
* `thomas_hale_turnaround.jpg`  
* `victor_hale_turnaround.jpg`

