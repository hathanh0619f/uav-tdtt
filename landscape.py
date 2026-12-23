"""Procedural scenery for the flight viewport. No external textures required."""
import random
from trees import boulders_for, forest_for, PINE_LAYERS
import numpy as np
from PyQt6.QtGui import QImage
from PyQt6.QtOpenGL import QOpenGLTexture


def landscape_texture():
    # Periodic value noise, with mipmaps to filter fine grass at a distance.
    n = 512
    rng = random.Random(19)
    field = np.zeros((n, n))
    for side, weight in [(8, .49), (16, .25), (32, .16), (64, .10), (128, .08), (256, .06), (512, .05)]:
        v = np.fromiter((rng.random() for _ in range(side**2)),float).reshape(side,side) - .5
        q = np.arange(n) * side / n
        i = q.astype(int)
        j = (i + 1) % side
        t = q - i
        t = t*t*(3-2*t)
        rows = v[:, i]*(1-t) + v[:, j]*t
        field += weight * (rows[i]*(1-t[:, None]) + rows[j]*t[:, None])
    pixels = np.clip(128 + field*325, 0, 255).astype(np.uint8)
    img = QImage(pixels.data, n, n, n, QImage.Format.Format_Grayscale8)
    tex = QOpenGLTexture(img.convertToFormat(QImage.Format.Format_RGBA8888))
    tex.setWrapMode(QOpenGLTexture.WrapMode.Repeat)
    tex.setMinificationFilter(QOpenGLTexture.Filter.LinearMipMapLinear)
    return tex


def forest(world, trunk, cone, sphere):
    """Bake foliage & solid boulders into static meshes once per (mission, map), including contact shadows."""
    trees = forest_for(world).trees
    if trees:
        x, z, h, r, kind = np.asarray(trees, dtype=float).T
        pine = kind.astype(bool)

        def batch(mesh, mask, y, width, height, depth, offset=0):
            if not np.any(mask):
                return np.zeros((0,), dtype=np.float32)
            data = np.broadcast_to(mesh.reshape(-1, 6), (int(mask.sum()), mesh.size // 6, 6)).copy()
            data[:, :, :3] *= np.column_stack((width, height, depth))[mask, None, :]
            data[:, :, :3] += np.column_stack((x + offset, y, z - offset * .78))[mask, None, :]
            # Shared positions get identical displacements to keep adjacent faces joined.
            if mesh is cone_side or mesh is sphere:
                pos = data[:,:,:3]
                phase = pos[:,:,0]*3.81+pos[:,:,2]*2.89
                jitter = np.sin(phase)*.095+np.cos(phase*2.4)*.05
                pos[:,:,0] += jitter*width[mask,None]
                pos[:,:,1] += jitter*height[mask,None]*.39
                pos[:,:,2] += np.cos(phase)*depth[mask,None]*.11
            return data.ravel().astype(np.float32)

        all_trees = np.ones(len(x), bool)
        sides = trunk.reshape(-1, 4, 18)
        shadow = sides[:, 2, :].copy()

        def shade_data(width):
            data = batch(shadow, all_trees, h*0+.074,r*width,h*0+.01,r*width)
            disk = shadow.reshape(-1,6)
            v = data.reshape(len(h),-1,6)
            v[:,:,3] = disk[:,2]
            v[:,:,4] = h[:,None]
            v[:,:,5] = disk[:,0]
            return data
        trunk_side = sides[:, :2, :].copy()
        cone_side = cone.reshape(-1, 2, 18)[:, 0, :].copy()
        is_burn = world.get("map_id") == "burn_forest"
        if is_burn:
            # Charred deadwood trunks + jagged broken bare branches (no green lollipop spheres!)
            main_trunks = batch(trunk_side, all_trees, h * .34, r * .13, h * .68, r * .13)
            limbs = []
            for sgn, tilt_x, h_f, sc in ((-1.0, 0.55, 0.56, 0.30), (1.0, -0.45, 0.44, 0.24)):
                d = np.broadcast_to(trunk_side.reshape(-1, 6), (len(x), trunk_side.size // 6, 6)).copy()
                px = d[:, :, 0] * (r[:, None] * .065)
                py = d[:, :, 1] * (h[:, None] * sc)
                pz = d[:, :, 2] * (r[:, None] * .065)
                # Tilt limb outward diagonally from upper trunk
                d[:, :, 0] = px * 0.72 + py * (0.68 * sgn) + x[:, None] + (sgn * r[:, None] * 0.22)
                d[:, :, 1] = -px * (0.68 * sgn) + py * 0.72 + h[:, None] * h_f
                d[:, :, 2] = pz + z[:, None] + tilt_x * r[:, None] * 0.14
                limbs.append(d.ravel().astype(np.float32))
            yield 'trunks', np.concatenate([main_trunks] + limbs)
            yield 'pines', np.zeros((0,), dtype=np.float32)
            yield 'crowns', np.zeros((0,), dtype=np.float32)
            yield 'shade', shade_data(.48)
        else:
            yield 'trunks', batch(trunk_side, all_trees, h * .24, r * .11, h * .48, r * .11)
            yield 'pines', np.concatenate([
                batch(cone_side, pine, h * base, r * size, h * .49, r * size, r*.055*np.sin(x+z+base*7))
                for base, size in PINE_LAYERS])
            yield 'crowns', np.concatenate([
                batch(sphere, ~pine, h*.70, r*.95, h*.34, r*.92),
                batch(sphere, ~pine, h*.58, r*.78, h*.24, r*.72, r*.39),
                batch(sphere, ~pine, h*.61, r*.72, h*.23, r*.79,-r*.43)])
            yield 'shade', shade_data(1.15)
    else:
        for nm in ('trunks', 'pines', 'crowns', 'shade'):
            yield nm, np.zeros((0,), dtype=np.float32)

    rocks = boulders_for(world).rocks
    if rocks:
        rx, rz, rr, rh = np.asarray(rocks, dtype=float).T
        rdata = np.broadcast_to(sphere.reshape(-1, 6), (len(rocks), sphere.size // 6, 6)).copy()
        rdata[:, :, :3] *= np.column_stack((rr * 1.05, rh * 0.62, rr * 0.96))[:, None, :]
        rdata[:, :, :3] += np.column_stack((rx, rh * 0.36, rz))[:, None, :]
        yield 'rocks', rdata.ravel().astype(np.float32)
    else:
        yield 'rocks', np.zeros((0,), dtype=np.float32)


FRAGMENT = """
#version 120
uniform vec3 u_camPos, u_color, u_emissive, u_sunDir, u_fogColor;
uniform vec3 u_skyZenith, u_sunColor, u_ambientLow, u_ambientHigh;
uniform vec3 u_floorA, u_floorB;
uniform float u_alpha, u_shininess, u_fogStart, u_fogEnd, u_time, u_hasRoad, u_mapMode;
uniform int u_surface;
uniform sampler2D u_noise;
varying vec3 v_worldPos, v_worldNorm, v_local;

float noiseAt(vec2 p) {return texture2D(u_noise,p).r;}
void main() {
    vec3 P = v_worldPos;
    vec3 N = normalize(v_worldNorm);
    vec3 L = normalize(u_sunDir);
    vec3 V = normalize(u_camPos - P);
    float d = length(u_camPos-P);
    if (u_surface==13) {
        float halo=exp(-pow(abs(V.y-.31)*3.8,2.));
        vec3 studio=mix(vec3(.025,.058,.105),vec3(.115,.24,.31),halo);
        float arc=abs(fract(atan(V.x,V.z)*3.1831)-.5);
        studio += vec3(.045,.077,.094)*(1.-smoothstep(0.,.01,arc))*halo;
        gl_FragColor=vec4(studio,1.);
        return;
    }
    if (u_surface==11) {
        float falloff=1.-smoothstep(.42,.95,length(v_local.xz));
        gl_FragColor=vec4(.014,.027,.053,u_alpha*falloff*(1.-smoothstep(145.,420.,d)));
        return;
    }
    if (u_surface==1) {
        vec3 ray = -V;
        if (ray.y <= 0.0) {
            vec3 valleyHaze = u_skyZenith * 0.55 + vec3(0.06, 0.04, 0.10);
            gl_FragColor = vec4(mix(u_fogColor, valleyHaze, smoothstep(0.0, 0.35, -ray.y)), 1.0);
            return;
        }
        float sun = max(0.,dot(ray,L));
        float elevation = max(ray.y,0.);
        vec3 midSky = mix(u_fogColor, u_skyZenith, 0.42);
        vec3 sky = mix(u_fogColor, midSky, smoothstep(0., 0.28, elevation));
        sky = mix(sky, u_skyZenith, smoothstep(0.22, 0.78, elevation));

        float disc = 1.-smoothstep(.026,.031,length(ray-L));
        float halo = pow(sun,12.)*.19+pow(sun,175.)*.37;
        sky += u_sunColor*halo;
        sky += u_sunColor*.11*pow(1.-elevation,6.)*sun;
        if (u_skyZenith.r < 0.12 && elevation > 0.12) {
            vec2 suv = ray.xz / (elevation + 0.15) * 3.8;
            float s1 = noiseAt(suv);
            float s2 = noiseAt(suv * 2.7 + vec2(0.37, 0.61));
            float spark = smoothstep(0.84, 0.94, s1 * s2 * 1.55);
            float tw = 0.55 + 0.45 * sin(u_time * 2.2 + s1 * 48.0);
            sky += vec3(0.75, 0.92, 1.0) * spark * tw * smoothstep(0.12, 0.35, elevation) * 0.85;
        }

        vec2 uv = ray.xz/(elevation+.09)*.10 + vec2(.0016*u_time,0.);
        uv *= vec2(.76,1.14);
        float density = noiseAt(uv)*.65+noiseAt(uv*3.1)*.25+noiseAt(uv*8.4)*.1;
        float cover = smoothstep(.46,.66,density)*smoothstep(.018,.17,elevation);
        float light = clamp(.48+3.*(density-noiseAt(uv+.013*L.xz)),0.,1.);
        vec3 cloudCol = mix(u_skyZenith*.58+u_fogColor*.31, u_sunColor*.74+u_fogColor*.33,light);
        if(u_skyZenith.r<.12) cloudCol*=.54;
        sky = mix(sky,cloudCol,cover*.78);
        sky = mix(sky,vec3(1.,.99,.86),disc*(1.-cover*.68));
        gl_FragColor=vec4(sky,1.);
        return;
    }
    if (u_surface==10) {
        // NaN-safe holographic Fresnel energy surface for rings, spires, beacons & shockwaves
        float fres10 = pow(max(0.0001, 1.0 - abs(dot(N, V))), 2.2);
        float pulse10 = 0.72 + 0.28 * sin(P.y * 0.65 - u_time * 4.5);
        vec3 holo = clamp((u_color * (0.58 + 0.62 * fres10) + u_emissive * (0.85 + 0.55 * fres10)) * pulse10, 0.0, 1.0);
        float fog10 = smoothstep(u_fogStart, u_fogEnd, d);
        float outA = (u_alpha >= 0.99) ? 1.0 : clamp(u_alpha * (0.45 + 0.65 * fres10), 0.0, 1.0);
        gl_FragColor = vec4(mix(holo, u_fogColor, fog10 * 0.75), outA);
        return;
    }
    vec3 base = u_color;
    float alpha = u_alpha;
    float gloss = .22;
    vec3 extraGlow = vec3(0.0);
    if (u_surface==14) {
        vec2 g = P.xz-vec2(300.,225.);
        vec2 lines = abs(fract(g*.1+.5)-.5)/max(fwidth(g*.1),vec2(.0001));
        float grid = 1.-smoothstep(.3,1.3,min(lines.x,lines.y));
        float axis = 1.-smoothstep(.08,.21,min(abs(g.x),abs(g.y)));
        float perimeter = 1.-smoothstep(.18,.42,abs(max(abs(g.x)-280.,abs(g.y)-205.)));
        base = vec3(.075,.135,.18)*(.85+.25*noiseAt(g*.03));
        extraGlow = grid*vec3(.12,.28,.31)+axis*vec3(.18,.57,.54)+perimeter*vec3(.96,.57,.12);
        gloss=.02;
    } else if (u_surface==12) {
        vec2 grid = abs(fract(P.xz*3.+.5)-.5)/max(fwidth(P.xz*3.),vec2(.0001));
        float ring = abs(length(v_local.xz)-.88);
        extraGlow = vec3(.10,.37,.45)*(.30*(1.-smoothstep(.1,1.,min(grid.x,grid.y)))+.85*(1.-smoothstep(.001,.005,ring)));
        base *= .78+.22*noiseAt(P.xz*.77);
    } else if (u_surface==2) {
        vec2 g = P.xz;
        float coarse=noiseAt(g*.0024);
        float grain=noiseAt(g*.015);
        float detail=noiseAt(g*.048);
        base=mix(u_floorA, u_floorB, smoothstep(.22,.78,coarse*.70+grain*.30));
        float grit=noiseAt(g*.57+vec2(coarse,grain)*.7);
        base *= (.84 + .16 * grain + .08 * (detail - .5))*(1.+.21*(grit-.5));
        gloss=.04;
        if (u_mapMode > 0.5 && u_mapMode < 1.5) {
            // Pine Valley: lush alpine meadow + crisp winding sparkling blue river!
            float riv = abs(g.x - 250. - 62. * sin(g.y * .014)) + 3.*(grain-.5);
            base *= mix(vec3(.57,.78,.68),vec3(1.12,1.08,.66),smoothstep(.25,.75,grain+detail*.21));
            float bank = smoothstep(11., 19., riv + 2.4*(detail-.5));
            base *= .96 + .09*detail + .05*(coarse-.5);
            float water = 1. - smoothstep(10., 12.2, riv);
            float rip = noiseAt(g*.09 + vec2(.04*u_time, -.06*u_time));
            vec3 riverCol = mix(vec3(.06, .34, .56), vec3(.28, .76, .88), .35 + .65*rip);
            vec3 shore = mix(vec3(.23,.20,.14),vec3(.60,.53,.37),smoothstep(9.,15.,riv+detail));
            shore *= .87+.22*grit;
            riverCol = mix(riverCol,vec3(.21,.48,.42),smoothstep(5.,11.,riv)*.65);
            base = mix(shore, base, bank);
            base = mix(base, riverCol, water);
            gloss = mix(gloss, .85, water);
            extraGlow = vec3(.02,.08,.11)*water+vec3(.36)*smoothstep(9.,11.,riv)*water*rip;
        } else if (u_mapMode > 1.5 && u_mapMode < 2.5) {
            // Volcanic Highlands: broad dark basalt slabs + crisp deep orange-red glowing lava veins
            float crackA = abs(noiseAt(g*.0048 + vec2(.12, .24)) - .5);
            float crackB = abs(noiseAt(g*.011 + vec2(.42, .11)) - .5);
            float seamA = 1. - smoothstep(.005, .022, crackA);
            float seamB = (1. - smoothstep(.004, .016, crackB)) * .65;
            float seam = max(seamA, seamB);
            float heatFade = 1. - smoothstep(120., 520., d);
            float pulse = .74 + .26 * sin(u_time * 2.1 + g.x * .03 + g.y * .025);
            vec3 lavaCol = mix(vec3(.88, .15, .015), vec3(1., .68, .14), seam * pulse);
            base = mix(vec3(.07, .06, .08), vec3(.14, .11, .11), smoothstep(.35, .82, coarse));
            extraGlow = lavaCol * (seam * (.32+.82*heatFade)+.16*exp(-crackA*22.))*smoothstep(.22,.60,grain);
            base *= .52+.76*detail;
            gloss = .16;
        } else if (u_mapMode > 4.5) {
            // Solar PV farm: compacted desert gravel + straight service access roads
            vec2 sg = abs(fract(g * 0.015 + 0.5) - 0.5);
            float road = 1. - smoothstep(0.032, 0.045, min(sg.x, sg.y));
            base = mix(vec3(.62, .56, .42), vec3(.48, .44, .32), coarse);
            base = mix(base, vec3(.24, .26, .30), road * 0.85);
            gloss = mix(.05, .14, road);
        } else if (u_mapMode > 3.5) {
            // Urban Inspection Grid: city blocks, asphalt avenues, dashed lane markers & sidewalks
            vec2 ug = abs(fract(g / 75.0 + 0.5) - 0.5) * 75.0;
            float avenue = 1. - smoothstep(6.2, 7.2, min(ug.x, ug.y));
            float walk = (1. - smoothstep(9.0, 9.8, min(ug.x, ug.y))) * (1. - avenue);
            float dash = (1. - smoothstep(0.25, 0.55, min(ug.x, ug.y))) * step(0.45, fract(max(g.x, g.y) * 0.09));
            base = mix(vec3(.24, .28, .26), vec3(.34, .37, .40), coarse);
            base = mix(base, vec3(.52, .54, .58), walk * 0.8);
            base = mix(base, vec3(.11, .12, .15), avenue);
            extraGlow = vec3(.95, .78, .20) * dash * avenue * 0.55;
            gloss = mix(.04, .22, avenue);
        } else if (u_mapMode > 2.5) {
            // Coastal Wind Bay: golden sandy beach band wrapping the vast turquoise bay
            float dLake = length(g - vec2(355., 215.))+15.*(grain-.5);
            float sand = (1. - smoothstep(132., 168., dLake)) * smoothstep(118., 130., dLake);
            base = mix(vec3(.24, .50, .30), base, smoothstep(.2, .8, coarse));
            base = mix(base, vec3(.90, .81, .57), sand * .92);
            gloss = .08;
        } else {
            // Red Rock Canyon: stratified terracotta sand dunes & desert ripples
            float dune = .5 + .5 * sin(g.x * .035 + g.y * .02 + grain * 2.5);
            base = mix(base, vec3(.82,.32,.13), dune*.39);
            base *= .91+.12*detail+.056*sin(g.x*3.+g.y*1.3+grain*22.)*(1.-smoothstep(20.,85.,d));
            gloss = .05;
        }
    } else if (u_surface==15) {
        // Metallic / anodized carbon & glass facade Fresnel sheen (UAV parts, solar PV, towers)
        float fres15 = pow(max(0.0001, 1.0 - abs(dot(N, V))), 2.6);
        vec3 envRefl = mix(u_fogColor, u_skyZenith, smoothstep(0.0, 0.75, reflect(-V, N).y));
        base = mix(base, envRefl * 0.85, 0.22 + 0.36 * fres15);
        gloss = 0.92;
    } else if (u_surface==16) {
        // Architectural glass curtain-wall with clean floor slabs & subtle sky reflection
        vec2 win = fract(vec2((P.x + P.z) * 0.28, P.y * 0.26));
        float slab = 1.0 - step(0.18, win.y);
        float mullion = 1.0 - step(0.10, win.x);
        float pane = (1.0 - slab) * (1.0 - mullion);
        float isNight = step(u_skyZenith.r, 0.14);
        float litSeed = step(0.64, noiseAt(floor(vec2(P.x + P.z, P.y) * 0.28) * 0.21));
        vec3 skyRefl = mix(u_fogColor * 0.75, u_skyZenith * 1.35 + vec3(0.16, 0.26, 0.38), 0.55);
        vec3 concrete = mix(vec3(.34, .38, .44), vec3(.48, .52, .58), max(0., dot(N, L)));
        base = mix(concrete, skyRefl, pane * 0.85);
        extraGlow = vec3(.98, .88, .64) * pane * litSeed * isNight * 0.42;
        gloss = mix(0.14, 0.86, pane);
    } else if (u_surface==17) {
        // Solar PV silicon cell grid with subtle crystalline sheen
        vec2 cell = fract(P.xz * 0.55);
        float gridLine = 1. - smoothstep(0.02, 0.06, min(cell.x, cell.y));
        float fres17 = pow(max(0.0001, 1.0 - abs(dot(N, V))), 2.5);
        base = mix(vec3(.06, .18, .44), vec3(.58, .72, .86), gridLine * 0.75);
        extraGlow = mix(u_skyZenith, u_sunColor, 0.4) * fres17 * 0.28;
        gloss = 0.94;
    } else if (u_surface==9) {
        // Stylized Monument-Valley / Astra-Relay terraced clay mesa bands
        float rockY = P.y+.85*sin(P.x*.16+P.z*.09)+noiseAt(P.xz*.02);
        float tier = floor(rockY * 0.14);
        float band = fract(rockY * 0.14);
        float strata = mod(tier, 3.0) / 2.0;
        vec3 clayA = u_color * vec3(1.06, 0.96, 0.88);
        vec3 clayB = u_color * vec3(0.76, 0.72, 0.84);
        base = mix(clayB,clayA,.22+.64*strata)*vec3(.86,.56,.42);
        base *= .84+.13*sin(rockY*1.8)+.08*sin(rockY*5.5);
        float sediment=noiseAt(P.xz*.041+vec2(P.y*.013,P.y*.027));
        base *= (0.86 + 0.14 * smoothstep(0.0, 0.18, band))*(.78+.4*sediment);
        if (N.y > 0.65) { base = mix(base, vec3(0.95, 0.76, 0.56), 0.28); }
        gloss = .06;
    } else if (u_surface==3) {
        vec2 uv = P.xz+P.y*vec2(.38,.69);
        float rock=noiseAt(uv*.028)*.6+noiseAt(uv*.18)*.4;
        rock+=.045*sin(P.y*.49+rock*4.+P.x*.024);
        if (u_mapMode > 0.5 && u_mapMode < 1.5) {
            // Pine Valley: lush alpine moss slopes & cool granite cliffs
            base=mix(vec3(.10,.30,.15),vec3(.42,.47,.46),smoothstep(.25,.78,rock+.40-N.y*.66));
        } else if (u_mapMode > 1.5 && u_mapMode < 2.5) {
            // Volcanic Highlands: dark charcoal basalt peaks with subtle ember rim near low cracks
            base=mix(vec3(.10,.09,.11),vec3(.26,.20,.19),smoothstep(.22,.82,rock+.36-N.y*.58));
            float lowGlow = (1. - smoothstep(0., 7., P.y)) * smoothstep(.58, .86, rock);
            extraGlow = vec3(.75, .18, .02) * lowGlow * .55;
        } else if (u_mapMode > 4.5) {
            // Solar Farm: pale warm sandstone / desert dunes backdrop
            base=mix(vec3(.64,.56,.40),vec3(.82,.75,.58),smoothstep(.20,.82,rock+.36-N.y*.50));
        } else if (u_mapMode > 3.5) {
            // Urban Grid: cool slate concrete hills
            base=mix(vec3(.28,.33,.40),vec3(.48,.53,.60),smoothstep(.22,.80,rock+.40-N.y*.55));
        } else if (u_mapMode > 2.5) {
            // Coastal Wind Bay: bright sea-cliff grass & pale limestone rock
            base=mix(vec3(.18,.44,.28),vec3(.64,.68,.66),smoothstep(.22,.78,rock+.44-N.y*.64));
        } else {
            base=mix(vec3(.56,.28,.18),vec3(.74,.44,.28),smoothstep(.2,.8,rock+.44-N.y*.60));
        }
        if (u_mapMode>.5 && u_mapMode<1.5)
            base=mix(base,vec3(.86,.91,.97),smoothstep(78.,116.,P.y+rock*25.+N.y*12.));
        base *= .54+rock*.88;
        gloss=.03;
    } else if (u_surface==4) {
        // Sample at different heights to break flat bands on upright crowns.
        float twig=noiseAt(P.xz*.32+vec2(.17,-.23)*P.y);
        base *= (.58+.82*noiseAt(P.xz*.021)+.12*twig)*mix(.72,1.,smoothstep(0.,2.,P.y));
        base += vec3(.026,.035,.009)*(twig-.5);
        base += vec3(.04,.065,.018)*smoothstep(1.,7.,P.y);
        base *= 1.+.045*sin(P.x*.73+P.z+.9*u_time)*smoothstep(1.,6.,P.y);
        gloss=0.;
    } else if (u_surface==5) {
        alpha *= 1.-smoothstep(.08,1.,length(v_local.xz));
        gloss=0.;
    } else if (u_surface==6 || u_surface==7) {
        float edge=abs(dot(N,V));
        float swirl=noiseAt(P.xz*.18+vec2(.03,-.08)*u_time+P.y*.073);
        alpha*=smoothstep(.0,.72,edge)*(.3+swirl);
        if (u_surface==6) {
            float heat=clamp(.69-.41*v_local.y+.72*(swirl-.5),0.,1.);
            alpha*=smoothstep(.04,.54,swirl-.26*v_local.y);
            vec3 flame=mix(vec3(1.,.08,.005),vec3(1.,.96,.39),heat*heat);
            gl_FragColor=vec4(flame,alpha);
            return;
        }
        base*=.75+swirl*.5;
        gloss=0.;
    } else if (u_surface==8) {
        vec2 flow = vec2(.003,-.005)*u_time;
        vec2 waves = vec2(noiseAt(P.xz*vec2(.024,.083)+flow),
                         noiseAt(P.zx*vec2(.038,.012)-flow*1.7))-.5;
        float radius = length(v_local.xz);
        float shoal = smoothstep(.63,1.,radius+.07*waves.x);
        vec3 wn = normalize(vec3(waves.x*.32,1.,waves.y*.37));
        float fres = pow(1.-clamp(dot(wn,V),0.,1.),4.);
        vec3 reflection = reflect(-V,wn);
        vec3 sea = mix(vec3(.013,.17,.29),vec3(.06,.72,.61),shoal);
        vec3 reflectedSky=mix(u_fogColor,u_skyZenith,smoothstep(.0,.8,reflection.y));
        float sparkle=pow(max(0.,dot(reflection,L)),320.);
        float foam=smoothstep(.968,1.,radius+waves.x*.04+.009*sin(u_time*2.+P.x*.42));
        base = mix(sea*(.93+waves.y*.35),reflectedSky,.14+.67*fres);
        extraGlow = sparkle*u_sunColor*1.28+foam*.68*u_sunColor;
        gloss=.04;
        N=wn;
    }
    vec3 ambient = mix(u_ambientLow, u_ambientHigh, .5+.5*N.y);
    float diffuse = max(dot(N,L),0.);
    float spec = pow(max(0.0001, dot(N,normalize(L+V+vec3(1e-5)))),max(2.,u_shininess))*gloss;
    vec3 lit = base*(ambient+u_sunColor*diffuse*.91)+u_sunColor*vec3(spec)+u_emissive+extraGlow;
    if (u_surface==0 || u_surface==9) {
        float rim = pow(max(0.0001, 1.0 - max(dot(N, V), 0.0)), 3.2) * (0.24 + 0.36 * max(0.0, N.y));
        lit += mix(u_sunColor, vec3(0.48, 0.95, 0.88), 0.25) * rim;
    }
    // Soft ACES filmic tone mapping for crisp sunset contrast without clipping
    lit = clamp((lit * (2.51 * lit + 0.03)) / (lit * (2.43 * lit + 0.59) + 0.14), 0.0, 1.0);
    float fog = smoothstep(u_fogStart,u_fogEnd,d);
    fog += (1.-fog)*.36*smoothstep(38.,520.,d)*exp(-max(P.y,0.)*.008);
    gl_FragColor=vec4(mix(lit,u_fogColor,fog),alpha);
}
"""
