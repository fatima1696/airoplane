import json
import math
import os
import bpy
import bmesh
from mathutils import Vector, Euler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX_DIR = os.path.join(ROOT, "assets", "generated")


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_smooth(obj):
    if obj.type != 'MESH':
        return
    for poly in obj.data.polygons:
        poly.use_smooth = True


def add_subsurf(obj, levels=2):
    mod = obj.modifiers.new(name="Subsurf", type='SUBSURF')
    mod.levels = levels
    mod.render_levels = levels


def create_principled_mat(name, color=(0.5, 0.5, 0.5, 1.0), metallic=0.0, roughness=0.4,
                          coat=0.0, transmission=0.0, emission=None, emission_strength=0.0, alpha=1.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Transmission Weight"].default_value = transmission
    bsdf.inputs["Alpha"].default_value = alpha
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = emission
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def create_image_mat(name, image_path, emission_strength=0.35, roughness=0.25):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Emission Strength"].default_value = emission_strength

    tex = nt.nodes.new("ShaderNodeTexImage")
    if os.path.exists(image_path):
        img = bpy.data.images.load(image_path)
        tex.image = img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    return mat


def build_lofted_fuselage(name, mat):
    """Builds a sleek aerodynamic fighter fuselage with elliptical cross-sections via bmesh."""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    # (x_pos, half_width_y, half_height_z, z_offset) — nose at +X, tail at -X
    stations = [
        (3.85, 0.015, 0.015, -0.05),
        (3.25, 0.14,  0.12,  -0.03),
        (2.40, 0.28,  0.22,   0.00),
        (1.45, 0.40,  0.30,   0.04),
        (0.45, 0.48,  0.34,   0.04),
        (-0.80, 0.54, 0.34,   0.02),
        (-2.10, 0.50, 0.30,   0.00),
        (-3.05, 0.42, 0.24,   0.00),
        (-3.25, 0.02, 0.02,   0.00),
    ]
    segs = 24
    rings = []
    for x, ry, rz, z0 in stations:
        ring = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            y = math.cos(ang) * ry
            z = math.sin(ang) * rz + z0
            # Subtle stealth chine flattening on belly
            if z < z0 - rz * 0.45:
                z = z0 - rz * 0.45 - (z0 - rz * 0.45 - z) * 0.35
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    for r in range(len(rings) - 1):
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((rings[r][i], rings[r][ni], rings[r + 1][ni], rings[r + 1][i]))

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()

    obj.data.materials.append(mat)
    set_smooth(obj)
    add_subsurf(obj, levels=2)
    return obj


def build_extruded_plate(name, points_xy, thickness, mat, bevel_width=0.025):
    """Builds a smooth beveled wing, canard, or stabilizer from 2D points."""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    verts = [bm.verts.new((x, y, -thickness / 2.0)) for (x, y) in points_xy]
    face = bm.faces.new(verts)
    geom = bmesh.ops.extrude_face_region(bm, geom=[face])
    extruded_verts = [e for e in geom["geom"] if isinstance(e, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=extruded_verts, vec=(0.0, 0.0, thickness))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()

    bev = obj.modifiers.new(name="Bevel", type='BEVEL')
    bev.width = bevel_width
    bev.segments = 3

    obj.data.materials.append(mat)
    set_smooth(obj)
    return obj


def build_vapor_cone_volume(parent):
    """Creates a true Cycles Principled Volume transonic vapor cone with animated noise & razor rear edge."""
    mesh = bpy.data.meshes.new("VaporConeMesh")
    obj = bpy.data.objects.new("VaporCone", mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent

    bm = bmesh.new()
    # Parabolic-flared cone from x=+0.75 (apex) back to x=-1.75 (sharp shock cutoff)
    rings_spec = [
        (0.85,  0.42),
        (0.35,  0.95),
        (-0.25, 1.55),
        (-0.95, 2.05),
        (-1.65, 2.38),
        (-1.72, 2.38),
    ]
    segs = 48
    outer_rings = []
    inner_rings = []
    for x, rad in rings_spec:
        o_ring = []
        i_ring = []
        inner_r = max(0.38, rad * 0.48)
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            cy, cz = math.cos(ang), math.sin(ang)
            o_ring.append(bm.verts.new((x, cy * rad, cz * rad)))
            i_ring.append(bm.verts.new((x, cy * inner_r, cz * inner_r)))
        outer_rings.append(o_ring)
        inner_rings.append(i_ring)

    for r in range(len(rings_spec) - 1):
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((outer_rings[r][i], outer_rings[r][ni], outer_rings[r + 1][ni], outer_rings[r + 1][i]))
            bm.faces.new((inner_rings[r][ni], inner_rings[r][i], inner_rings[r + 1][i], inner_rings[r + 1][ni]))

    # Cap front & razor-sharp rear shock disc
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((outer_rings[0][ni], outer_rings[0][i], inner_rings[0][i], inner_rings[0][ni]))
        bm.faces.new((outer_rings[-1][i], outer_rings[-1][ni], inner_rings[-1][ni], inner_rings[-1][i]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    set_smooth(obj)

    # Volumetric cloud shader with animated 3D noise and density driver
    mat = bpy.data.materials.new("VaporConeVolumeMat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (0.94, 0.97, 1.0, 1.0)
    vol.inputs["Anisotropy"].default_value = 0.45
    vol.inputs["Emission Color"].default_value = (0.85, 0.94, 1.0, 1.0)
    vol.inputs["Emission Strength"].default_value = 0.06

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.6
    noise.inputs["Detail"].default_value = 5.0
    noise.inputs["Roughness"].default_value = 0.58

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.34
    ramp.color_ramp.elements[0].color = (0.15, 0.15, 0.15, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    density_val = nt.nodes.new("ShaderNodeValue")
    density_val.name = "ConeDensity"
    density_val.outputs[0].default_value = 2.4

    mult = nt.nodes.new("ShaderNodeMath")
    mult.operation = 'MULTIPLY'

    nt.links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mult.inputs[0])
    nt.links.new(density_val.outputs[0], mult.inputs[1])
    nt.links.new(mult.outputs["Value"], vol.inputs["Density"])
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])

    obj.data.materials.append(mat)
    return obj, density_val, mapping


def build_jet_rig():
    """Creates the complete original Euro-delta canard interceptor + volumetric vapor cone."""
    jet_root = bpy.data.objects.new("JetRoot", None)
    bpy.context.collection.objects.link(jet_root)

    # Aerospace brushed titanium-grey hull shader with procedural panel variation
    hull_mat = create_principled_mat("JetHullMat", color=(0.34, 0.38, 0.43, 1.0), metallic=0.68, roughness=0.32, coat=0.2)
    nt = hull_mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.inputs["Scale"].default_value = 6.0
    brick.inputs["Mortar Size"].default_value = 0.015
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.08
    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])
    nt.links.new(brick.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    dark_mat = create_principled_mat("JetDarkTrim", color=(0.08, 0.10, 0.13, 1.0), metallic=0.75, roughness=0.38)
    cyan_mat = create_principled_mat("JetAccentCyan", color=(0.06, 0.58, 0.85, 1.0), metallic=0.35, roughness=0.25, coat=0.5)
    canopy_mat = create_principled_mat("JetCanopyGlass", color=(0.05, 0.12, 0.22, 1.0), metallic=0.1, roughness=0.04, coat=1.0, transmission=0.65)
    burner_mat = create_principled_mat("AfterburnerMat", color=(1.0, 0.45, 0.08, 1.0), emission=(1.0, 0.42, 0.06, 1.0), emission_strength=18.0, alpha=0.85)

    fuselage = build_lofted_fuselage("JetFuselage", hull_mat)
    fuselage.parent = jet_root

    # Nose radome cap
    bpy.ops.mesh.primitive_cone_add(vertices=28, radius1=0.145, radius2=0.012, depth=0.72, location=(3.55, 0.0, -0.04))
    nose = bpy.context.active_object
    nose.rotation_euler = (0.0, math.pi / 2.0, 0.0)
    nose.data.materials.append(dark_mat)
    set_smooth(nose)
    nose.parent = jet_root

    # Glass bubble canopy
    bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=16, radius=0.30, location=(1.42, 0.0, 0.28))
    canopy = bpy.context.active_object
    canopy.scale = (3.1, 0.88, 0.72)
    canopy.data.materials.append(canopy_mat)
    set_smooth(canopy)
    canopy.parent = jet_root

    # Swept delta wings (left & right)
    wing_pts = [(1.15, 0.36), (-1.95, 3.05), (-2.55, 2.90), (-2.25, 0.38)]
    l_wing = build_extruded_plate("LeftWing", wing_pts, 0.09, hull_mat)
    l_wing.parent = jet_root
    r_wing = build_extruded_plate("RightWing", [(x, -y) for (x, y) in wing_pts], 0.09, hull_mat)
    r_wing.parent = jet_root

    # Forward canards (distinct Euro-delta silhouette)
    canard_pts = [(2.25, 0.28), (1.45, 1.12), (1.18, 1.02), (1.52, 0.30)]
    l_canard = build_extruded_plate("LeftCanard", canard_pts, 0.055, cyan_mat, bevel_width=0.015)
    l_canard.location.z = 0.05
    l_canard.parent = jet_root
    r_canard = build_extruded_plate("RightCanard", [(x, -y) for (x, y) in canard_pts], 0.055, cyan_mat, bevel_width=0.015)
    r_canard.location.z = 0.05
    r_canard.parent = jet_root

    # Twin canted vertical stabilizers
    fin_pts = [(-1.35, 0.0), (-2.45, 1.28), (-2.95, 1.22), (-2.65, 0.0)]
    for side in (-1, 1):
        fin = build_extruded_plate(f"TailFin_{side}", fin_pts, 0.06, dark_mat, bevel_width=0.015)
        fin.rotation_euler = (math.pi / 2.0 + side * 0.24, 0.0, 0.0)
        fin.location = (0.0, side * 0.34, 0.18)
        fin.parent = jet_root

    # Twin exhaust nozzles & glowing afterburner plumes
    for side in (-1, 1):
        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.18, depth=0.52, location=(-3.15, side * 0.22, -0.02))
        noz = bpy.context.active_object
        noz.rotation_euler = (0.0, math.pi / 2.0, 0.0)
        noz.data.materials.append(dark_mat)
        set_smooth(noz)
        noz.parent = jet_root

        bpy.ops.mesh.primitive_cone_add(vertices=20, radius1=0.14, radius2=0.01, depth=1.05, location=(-3.88, side * 0.22, -0.02))
        flame = bpy.context.active_object
        flame.rotation_euler = (0.0, -math.pi / 2.0, 0.0)
        flame.data.materials.append(burner_mat)
        set_smooth(flame)
        flame.parent = jet_root

    cone_obj, cone_density, cone_mapping = build_vapor_cone_volume(jet_root)
    return jet_root, cone_obj, cone_density, cone_mapping


def build_ocean_desert_surface():
    """Creates an animated ocean wave surface that smoothly morphs into sunlit desert dunes."""
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=40, y_subdivisions=40, size=240.0, location=(0.0, 0.0, -6.0))
    ground = bpy.context.active_object
    ground.name = "OceanDesertGround"
    set_smooth(ground)

    mat = bpy.data.materials.new("OceanDesertMat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix_fac = nt.nodes.new("ShaderNodeValue")
    mix_fac.name = "DesertMix"
    mix_fac.outputs[0].default_value = 0.0

    # Ocean shader: deep marine teal-blue with animated multi-scale wave ripples
    ocean_bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    ocean_bsdf.inputs["Base Color"].default_value = (0.012, 0.075, 0.135, 1.0)
    ocean_bsdf.inputs["Roughness"].default_value = 0.08
    ocean_bsdf.inputs["IOR"].default_value = 1.333
    ocean_bsdf.inputs["Coat Weight"].default_value = 0.65

    tc = nt.nodes.new("ShaderNodeTexCoord")
    ocean_map = nt.nodes.new("ShaderNodeMapping")
    ocean_map.inputs["Scale"].default_value = (0.14, 0.14, 0.14)
    wave_noise = nt.nodes.new("ShaderNodeTexNoise")
    wave_noise.inputs["Scale"].default_value = 4.5
    wave_noise.inputs["Detail"].default_value = 8.0
    wave_noise.inputs["Roughness"].default_value = 0.55
    ocean_bump = nt.nodes.new("ShaderNodeBump")
    ocean_bump.inputs["Strength"].default_value = 0.32
    ocean_bump.inputs["Distance"].default_value = 0.25

    nt.links.new(tc.outputs["Object"], ocean_map.inputs["Vector"])
    nt.links.new(ocean_map.outputs["Vector"], wave_noise.inputs["Vector"])
    nt.links.new(wave_noise.outputs["Fac"], ocean_bump.inputs["Height"])
    nt.links.new(ocean_bump.outputs["Normal"], ocean_bsdf.inputs["Normal"])

    # Desert shader: warm ochre sand dunes with wind ripples
    desert_bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    desert_bsdf.inputs["Base Color"].default_value = (0.56, 0.35, 0.17, 1.0)
    desert_bsdf.inputs["Roughness"].default_value = 0.88
    dune_wave = nt.nodes.new("ShaderNodeTexWave")
    dune_wave.inputs["Scale"].default_value = 0.45
    dune_wave.inputs["Distortion"].default_value = 3.2
    dune_wave.inputs["Detail"].default_value = 4.0
    desert_bump = nt.nodes.new("ShaderNodeBump")
    desert_bump.inputs["Strength"].default_value = 0.65
    nt.links.new(ocean_map.outputs["Vector"], dune_wave.inputs["Vector"])
    nt.links.new(dune_wave.outputs["Fac"], desert_bump.inputs["Height"])
    nt.links.new(desert_bump.outputs["Normal"], desert_bsdf.inputs["Normal"])

    nt.links.new(mix_fac.outputs[0], mix.inputs["Fac"])
    nt.links.new(ocean_bsdf.outputs["BSDF"], mix.inputs[1])
    nt.links.new(desert_bsdf.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    ground.data.materials.append(mat)
    return ground, mix_fac, ocean_map


def build_airfoil_rig(total_frames, fps):
    """Creates the Airfoil Wind Tunnel + Normal Shockwave cutaway rig (Shots 2 & 5)."""
    root_obj = bpy.data.objects.new("AirfoilRig", None)
    bpy.context.collection.objects.link(root_obj)

    foil_mat = create_principled_mat("AirfoilMetal", color=(0.18, 0.24, 0.32, 1.0), metallic=0.65, roughness=0.28, coat=0.3)
    # Sculpted NACA-style airfoil profile in XZ plane
    n_pts = 28
    foil_pts = []
    for i in range(n_pts):
        u = i / float(n_pts - 1)
        x = -2.4 + u * 4.8
        # Upper camber curve
        z = 0.78 * math.sin(math.pi * (u ** 0.75))
        foil_pts.append((x, z))
    for i in range(n_pts - 2, 0, -1):
        u = i / float(n_pts - 1)
        x = -2.4 + u * 4.8
        z = -0.14 * math.sin(math.pi * u)
        foil_pts.append((x, z))

    foil = build_extruded_plate("AirfoilSection", foil_pts, 1.8, foil_mat, bevel_width=0.05)
    foil.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    foil.location = (0.0, 0.0, -0.55)
    foil.parent = root_obj

    # Subtle framing rails above and below
    rail_mat = create_principled_mat("TunnelRailMat", color=(0.06, 0.58, 0.88, 1.0), emission=(0.15, 0.72, 0.98, 1.0), emission_strength=2.4)
    for z_pos in (-2.05, 2.35):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, z_pos))
        rail = bpy.context.active_object
        rail.scale = (6.2, 0.08, 0.06)
        rail.data.materials.append(rail_mat)
        rail.parent = root_obj

    # Normal shockwave glowing plane (toggled visible in Shot 5)
    shock_mat = create_principled_mat(
        "ShockwaveMat",
        color=(1.0, 0.42, 0.12, 1.0),
        emission=(1.0, 0.45, 0.10, 1.0),
        emission_strength=6.0,
        alpha=0.52,
    )
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.62, 0.0, 0.55))
    shock_wall = bpy.context.active_object
    shock_wall.name = "NormalShockWall"
    shock_wall.scale = (0.09, 2.2, 3.8)
    shock_wall.data.materials.append(shock_mat)
    shock_wall.parent = root_obj

    # Airflow particles (72 smooth glowing spheres moving across the airfoil)
    droplet_mat_cool = create_principled_mat("DropletCool", color=(0.82, 0.95, 1.0, 1.0), emission=(0.55, 0.85, 1.0, 1.0), emission_strength=2.2)
    droplet_mat_warm = create_principled_mat("DropletWarm", color=(1.0, 0.72, 0.42, 1.0), emission=(1.0, 0.58, 0.25, 1.0), emission_strength=1.8)

    particles = []
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.075)
    base_sphere = bpy.context.active_object
    base_mesh = base_sphere.data
    bpy.data.objects.remove(base_sphere, do_unlink=True)

    for i in range(72):
        p = bpy.data.objects.new(f"FlowDrop_{i:02d}", base_mesh)
        bpy.context.collection.objects.link(p)
        p.parent = root_obj
        p.data.materials.append(droplet_mat_cool if i % 4 != 0 else droplet_mat_warm)
        lane = 0.22 + ((i * 0.6180339) % 1.0) * 1.75
        x0 = ((i * 1.37) % 6.4) - 3.2
        y_off = (((i * 0.43) % 1.0) - 0.5) * 1.1
        speed = 2.6 + ((i * 0.29) % 1.0) * 0.9
        particles.append((p, x0, lane, y_off, speed))

    return root_obj, shock_wall, particles


def build_instrument_rig():
    """Creates vertically stacked 9:16-friendly textured Barometric Dial + Glass Vapor Chamber + Thermometer."""
    root_obj = bpy.data.objects.new("InstrumentRig", None)
    bpy.context.collection.objects.link(root_obj)

    bezel_mat = create_principled_mat("BezelMetal", color=(0.22, 0.27, 0.34, 1.0), metallic=0.85, roughness=0.22)
    needle_mat = create_principled_mat("NeedleOrange", color=(1.0, 0.38, 0.08, 1.0), emission=(1.0, 0.42, 0.08, 1.0), emission_strength=4.0)
    glass_mat = create_principled_mat("ChamberGlass", color=(0.82, 0.92, 1.0, 1.0), roughness=0.05, transmission=0.88, coat=1.0)
    dial_mat = create_image_mat("PressureDialTex", os.path.join(TEX_DIR, "pressure_dial.png"), emission_strength=0.65)
    thermo_mat = create_image_mat("ThermoScaleTex", os.path.join(TEX_DIR, "thermo_scale.png"), emission_strength=0.65)

    # TOP: Barometric Pressure Gauge (centered at Z = +1.75 so it never clips in 9:16!)
    dial_group = bpy.data.objects.new("PressureDialGroup", None)
    bpy.context.collection.objects.link(dial_group)
    dial_group.location = (0.0, 0.0, 1.75)
    dial_group.parent = root_obj

    bpy.ops.mesh.primitive_torus_add(major_radius=1.35, minor_radius=0.14, major_segments=48, minor_segments=16)
    bezel = bpy.context.active_object
    bezel.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    bezel.data.materials.append(bezel_mat)
    set_smooth(bezel)
    bezel.parent = dial_group

    # Textured UV plane for dial face
    bpy.ops.mesh.primitive_circle_add(vertices=48, radius=1.30, fill_type='NGON')
    dial_face = bpy.context.active_object
    dial_face.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    dial_face.location = (0.0, 0.04, 0.0)
    # Create clean planar UV coordinates [0..1]
    uv_layer = dial_face.data.uv_layers.new(name="UVMap")
    for loop in dial_face.data.loops:
        v = dial_face.data.vertices[loop.vertex_index].co
        uv_layer.data[loop.index].uv = (v.x / 2.6 + 0.5, v.y / 2.6 + 0.5)
    dial_face.data.materials.append(dial_mat)
    dial_face.parent = dial_group

    # Animated Needle Pivot
    needle_pivot = bpy.data.objects.new("NeedlePivot", None)
    bpy.context.collection.objects.link(needle_pivot)
    needle_pivot.location = (0.0, -0.08, 0.0)
    needle_pivot.parent = dial_group

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.42))
    needle = bpy.context.active_object
    needle.scale = (0.075, 0.04, 0.95)
    needle.data.materials.append(needle_mat)
    needle.parent = needle_pivot

    # BOTTOM-LEFT: Glass Expansion Chamber with Volumetric Mist
    chamber_group = bpy.data.objects.new("ExpansionChamber", None)
    bpy.context.collection.objects.link(chamber_group)
    chamber_group.location = (-0.75, 0.0, -1.65)
    chamber_group.parent = root_obj

    bpy.ops.mesh.primitive_cylinder_add(vertices=36, radius=0.88, depth=2.55, end_fill_type='NOTHING')
    glass_cyl = bpy.context.active_object
    glass_cyl.data.materials.append(glass_mat)
    set_smooth(glass_cyl)
    glass_cyl.parent = chamber_group

    for z_cap in (-1.34, 1.34):
        bpy.ops.mesh.primitive_cylinder_add(vertices=36, radius=0.96, depth=0.18, location=(0.0, 0.0, z_cap))
        cap = bpy.context.active_object
        cap.data.materials.append(bezel_mat)
        set_smooth(cap)
        cap.parent = chamber_group

    # Volumetric Mist inside chamber
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.78, depth=2.35)
    mist_cyl = bpy.context.active_object
    mist_mat = bpy.data.materials.new("ChamberMistVol")
    mist_mat.use_nodes = True
    nt = mist_mat.node_tree
    nt.nodes.clear()
    m_out = nt.nodes.new("ShaderNodeOutputMaterial")
    m_vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    m_vol.inputs["Color"].default_value = (0.90, 0.96, 1.0, 1.0)
    m_vol.inputs["Emission Color"].default_value = (0.78, 0.92, 1.0, 1.0)
    m_vol.inputs["Emission Strength"].default_value = 0.25
    mist_density = nt.nodes.new("ShaderNodeValue")
    mist_density.outputs[0].default_value = 0.0
    nt.links.new(mist_density.outputs[0], m_vol.inputs["Density"])
    nt.links.new(m_vol.outputs["Volume"], m_out.inputs["Volume"])
    mist_cyl.data.materials.append(mist_mat)
    mist_cyl.parent = chamber_group

    # BOTTOM-RIGHT: Textured Graduated Thermometer + Animated Mercury Column
    thermo_group = bpy.data.objects.new("ThermometerGroup", None)
    bpy.context.collection.objects.link(thermo_group)
    thermo_group.location = (1.05, 0.0, -1.65)
    thermo_group.parent = root_obj

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.25, 0.06, 0.0))
    scale_plate = bpy.context.active_object
    scale_plate.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    scale_plate.scale = (1.28, 2.56, 1.0)
    scale_plate.data.materials.append(thermo_mat)
    scale_plate.parent = thermo_group

    mercury_mat = create_principled_mat("MercuryCol", color=(0.22, 0.78, 1.0, 1.0), emission=(0.22, 0.78, 1.0, 1.0), emission_strength=3.5)
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.09, depth=2.1, location=(-0.18, -0.05, -1.05))
    mercury = bpy.context.active_object
    # Shift origin to bottom of cylinder so scaling Z shrinks downward cleanly
    for v in mercury.data.vertices:
        v.co.z += 1.05
    mercury.data.materials.append(mercury_mat)
    set_smooth(mercury)
    mercury.parent = thermo_group

    return root_obj, needle_pivot, mist_density, mercury


def setup_world_and_lights():
    scene = bpy.context.scene
    world = bpy.data.worlds.new("AerospaceWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    mix = nt.nodes.new("ShaderNodeMixShader")
    studio_mix = nt.nodes.new("ShaderNodeValue")
    studio_mix.name = "StudioMix"
    studio_mix.outputs[0].default_value = 0.0

    # Physical Nishita Sky for realistic sunlit outdoor shots
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = 'NISHITA'
    sky.sun_disc = True
    sky.sun_elevation = math.radians(22.0)
    sky.sun_rotation = math.radians(38.0)
    sky.air_density = 1.15
    sky.dust_density = 1.1

    bg_sky = nt.nodes.new("ShaderNodeBackground")
    bg_sky.inputs["Strength"].default_value = 0.85

    # Dark slate studio background for engineering cutaways & instruments
    bg_studio = nt.nodes.new("ShaderNodeBackground")
    bg_studio.inputs["Color"].default_value = (0.025, 0.042, 0.072, 1.0)
    bg_studio.inputs["Strength"].default_value = 1.0

    nt.links.new(sky.outputs["Color"], bg_sky.inputs["Color"])
    nt.links.new(studio_mix.outputs[0], mix.inputs["Fac"])
    nt.links.new(bg_sky.outputs["Background"], mix.inputs[1])
    nt.links.new(bg_studio.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    # Studio Key + Cyan Rim Area Lights (help pop metallic details on jet & instruments)
    bpy.ops.object.light_add(type='AREA', location=(7.0, -9.0, 8.0))
    key = bpy.context.active_object
    key.data.energy = 1400.0
    key.data.size = 6.0
    key.data.color = (1.0, 0.96, 0.90)
    key.rotation_euler = (math.radians(52), 0.0, math.radians(38))

    bpy.ops.object.light_add(type='AREA', location=(-8.0, 7.0, 5.0))
    rim = bpy.context.active_object
    rim.data.energy = 900.0
    rim.data.size = 5.0
    rim.data.color = (0.45, 0.82, 1.0)
    rim.rotation_euler = (math.radians(-60), 0.0, math.radians(-135))

    return studio_mix


def point_camera(cam, pos, target):
    cam.location = Vector(pos)
    direction = Vector(target) - cam.location
    rot_quat = direction.to_track_quat('-Z', 'Y')
    cam.rotation_euler = rot_quat.to_euler()


def build_scene(timeline_path: str, quality: str = "hd"):
    with open(timeline_path, "r", encoding="utf-8") as f:
        tl = json.load(f)

    fps = int(tl["meta"]["fps"])
    total_frames = int(tl["meta"]["total_frames"])
    shots = tl["shots"]

    clear_scene()
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 3
    scene.cycles.volume_bounces = 0
    scene.cycles.transparent_max_bounces = 6

    if quality == "preview":
        scene.render.resolution_x = 540
        scene.render.resolution_y = 960
        scene.cycles.samples = 12
    else:
        scene.render.resolution_x = 1080
        scene.render.resolution_y = 1920
        scene.cycles.samples = 20

    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Punchy'

    studio_mix = setup_world_and_lights()
    jet_root, cone_obj, cone_density, cone_mapping = build_jet_rig()
    ground, desert_mix, ocean_map = build_ocean_desert_surface()
    airfoil_rig, shock_wall, particles = build_airfoil_rig(total_frames, fps)
    inst_rig, needle_pivot, mist_density, mercury = build_instrument_rig()

    # Camera configured with HORIZONTAL sensor fit so 9:16 vertical framing is predictable and never crops subjects!
    bpy.ops.object.camera_add(location=(0.0, -12.0, 2.0))
    cam = bpy.context.active_object
    cam.data.sensor_fit = 'HORIZONTAL'
    cam.data.sensor_width = 36.0
    cam.data.lens = 35.0
    cam.data.clip_end = 500.0
    scene.camera = cam

    # Animate ground waves & vapor cone turbulence continuously across full timeline
    ocean_map.inputs["Location"].default_value = (0.0, 0.0, 0.0)
    ocean_map.inputs["Location"].keyframe_insert(data_path="default_value", frame=1)
    ocean_map.inputs["Location"].default_value = (total_frames * 0.14, 0.0, 0.0)
    ocean_map.inputs["Location"].keyframe_insert(data_path="default_value", frame=total_frames)

    cone_mapping.inputs["Location"].default_value = (0.0, 0.0, 0.0)
    cone_mapping.inputs["Location"].keyframe_insert(data_path="default_value", frame=1)
    cone_mapping.inputs["Location"].default_value = (total_frames * 0.12, 0.0, 0.0)
    cone_mapping.inputs["Location"].keyframe_insert(data_path="default_value", frame=total_frames)

    # Helper to toggle hierarchy visibility cleanly via keyframes
    def set_group_vis(root_o, visible, frame):
        for o in [root_o] + list(root_o.children_recursive):
            o.hide_render = not visible
            o.hide_viewport = not visible
            o.keyframe_insert(data_path="hide_render", frame=frame)
            o.keyframe_insert(data_path="hide_viewport", frame=frame)

    # Camera presets carefully framed for 9:16 vertical (zero clipping!)
    cam_presets = {
        "ocean_flyby":        ((-6.8, -11.5, 2.6), (3.2, -11.8, 1.8), (0.0, 0.0, 0.0)),
        "airfoil_tunnel":     ((0.0,  -8.2,  0.4), (0.5, -7.2,  0.4), (0.0, 0.0, 0.2)),
        "instrument_chamber": ((0.0,  -7.8,  0.1), (0.0, -7.2,  0.1), (0.0, 0.0, 0.1)),
        "humid_sea_pass":     ((-5.5, -11.2, -1.6), (4.2, -10.8, 0.8), (0.0, 0.0, 0.1)),
        "shockwave_slice":    ((-0.8, -7.6,  0.4), (0.8, -7.0,  0.4), (0.1, 0.0, 0.2)),
        "topdown_cycle":      ((0.0,  -0.2, 13.5), (0.0, -0.2, 11.8), (0.0, 0.0, 0.0)),
        "desert_contrast":    ((5.8,  -11.5, 2.5), (-4.2, -11.8, 2.0), (0.0, 0.0, 0.0)),
    }

    for shot in shots:
        sc = shot["scene"]
        f0 = max(1, int(shot["start_frame"]))
        f1 = min(total_frames, int(shot["end_frame"]))
        f_mid = (f0 + f1) // 2

        is_outdoor = sc in ("ocean_flyby", "humid_sea_pass", "topdown_cycle", "desert_contrast")
        is_airfoil = sc in ("airfoil_tunnel", "shockwave_slice")
        is_inst = (sc == "instrument_chamber")

        set_group_vis(jet_root, is_outdoor, f0)
        set_group_vis(ground, is_outdoor, f0)
        set_group_vis(airfoil_rig, is_airfoil, f0)
        set_group_vis(inst_rig, is_inst, f0)

        # World background switch (Physical Sky vs Dark Engineering Studio)
        studio_mix.outputs[0].default_value = 0.0 if is_outdoor else 1.0
        studio_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
        studio_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f1)

        # Camera smooth interpolation across shot
        pos_a, pos_b, tgt = cam_presets[sc]
        point_camera(cam, pos_a, tgt)
        cam.keyframe_insert(data_path="location", frame=f0)
        cam.keyframe_insert(data_path="rotation_euler", frame=f0)

        point_camera(cam, pos_b, tgt)
        cam.keyframe_insert(data_path="location", frame=f1)
        cam.keyframe_insert(data_path="rotation_euler", frame=f1)

        # Scene-specific hero animations
        if sc == "ocean_flyby":
            desert_mix.outputs[0].default_value = 0.0
            desert_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
            cone_density.outputs[0].default_value = 2.6
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f1)

        elif sc == "humid_sea_pass":
            desert_mix.outputs[0].default_value = 0.0
            desert_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
            # Cone blooms dynamically when air drops below dew point
            cone_density.outputs[0].default_value = 0.0
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
            cone_density.outputs[0].default_value = 2.8
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f_mid)
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f1)

        elif sc == "topdown_cycle":
            desert_mix.outputs[0].default_value = 0.0
            desert_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
            cone_density.outputs[0].default_value = 2.8
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f0)

        elif sc == "desert_contrast":
            # First half: humid ocean + vapor cone -> Second half: dry desert + cone vanishes!
            desert_mix.outputs[0].default_value = 0.0
            desert_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
            desert_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f_mid - 12)
            desert_mix.outputs[0].default_value = 1.0
            desert_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f_mid + 12)
            desert_mix.outputs[0].keyframe_insert(data_path="default_value", frame=f1)

            cone_density.outputs[0].default_value = 2.6
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f_mid - 10)
            cone_density.outputs[0].default_value = 0.0
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f_mid + 8)
            cone_density.outputs[0].keyframe_insert(data_path="default_value", frame=f1)

        elif sc == "instrument_chamber":
            # Pressure needle sweeps from 1.0 BAR (-0.75 rad) to 0.75 BAR (+0.45 rad)
            needle_pivot.rotation_euler = (0.0, -0.75, 0.0)
            needle_pivot.keyframe_insert(data_path="rotation_euler", frame=f0)
            needle_pivot.rotation_euler = (0.0, 0.45, 0.0)
            needle_pivot.keyframe_insert(data_path="rotation_euler", frame=f_mid + 18)

            # Mercury column drops from +20°C (scale 0.92) down below Dew Point (scale 0.28)
            mercury.scale = (1.0, 1.0, 0.92)
            mercury.keyframe_insert(data_path="scale", frame=f0)
            mercury.scale = (1.0, 1.0, 0.28)
            mercury.keyframe_insert(data_path="scale", frame=f_mid + 24)

            # Mist blooms inside glass chamber once temp crosses dew point
            mist_density.outputs[0].default_value = 0.0
            mist_density.outputs[0].keyframe_insert(data_path="default_value", frame=f0)
            mist_density.outputs[0].keyframe_insert(data_path="default_value", frame=f_mid - 8)
            mist_density.outputs[0].default_value = 2.2
            mist_density.outputs[0].keyframe_insert(data_path="default_value", frame=f1)

        elif is_airfoil:
            show_shock = (sc == "shockwave_slice")
            shock_wall.hide_render = not show_shock
            shock_wall.hide_viewport = not show_shock
            shock_wall.keyframe_insert(data_path="hide_render", frame=f0)
            shock_wall.keyframe_insert(data_path="hide_viewport", frame=f0)

            # Animate airflow droplets smoothly across the airfoil every 4 frames
            for fr in range(f0, f1 + 1, 4):
                t_sec = fr / float(fps)
                for p, x0, lane, y_off, speed in particles:
                    rx = ((x0 + t_sec * speed + 3.2) % 6.4) - 3.2
                    bump = math.exp(-((rx + 0.1) / 1.65) ** 2) * 0.85
                    rz = -0.35 + lane + bump * (1.0 - lane * 0.22)
                    p.location = (rx, y_off, rz)
                    if show_shock and -1.2 < rx < 0.62:
                        sc_val = 1.45
                    elif show_shock and rx >= 0.62:
                        sc_val = 0.45
                    else:
                        sc_val = 1.0
                    p.scale = (sc_val, sc_val, sc_val)
                    p.keyframe_insert(data_path="location", frame=fr)
                    p.keyframe_insert(data_path="scale", frame=fr)

    # Make camera cuts instantaneous (CONSTANT interpolation at shot boundaries)
    if cam.animation_data and cam.animation_data.action:
        for fc in cam.animation_data.action.fcurves:
            for idx_k, kp in enumerate(fc.keyframe_points):
                # End of each shot holds linear to next shot start? Better: odd indices are shot ends -> CONSTANT jump to next shot!
                if idx_k % 2 == 1:
                    kp.interpolation = 'CONSTANT'
                else:
                    kp.interpolation = 'BEZIER'

    return scene, total_frames, fps
