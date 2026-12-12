# Lecture notes 2: Lighting, shading and textures

## 1. Local illumination and the Phong model
The Phong model adds three terms for each light:
- Ambient: a constant, standing in for indirect light. Color = k_a * I_a.
- Diffuse: depends on the angle between the surface normal N and the direction to the light L. Color = k_d * I * max(0, N . L). This is Lambert's cosine law.
- Specular: the shiny highlight. Color = k_s * I * max(0, R . V)^n, where R is the reflection of L about N, V is the direction to the viewer and n is the shininess. A larger n gives a smaller, sharper highlight.
The Blinn-Phong variant uses the half-vector H = normalize(L + V) and max(0, N . H)^n; it is cheaper and is what many engines use.
All vectors in the formulas must be normalized and in the same space (usually eye space or world space).

## 2. Flat, Gouraud and Phong shading
- Flat shading: one color per triangle, computed from the face normal.
- Gouraud shading: compute lighting at the vertices and interpolate the colors; fast but can miss highlights that fall inside a triangle.
- Phong shading (per-fragment): interpolate the normals and compute lighting at each pixel. Not the same as the Phong lighting model, although the names are often confused.

## 3. Normals
When a model is transformed by M, normals must be transformed by the inverse transpose of the upper-left 3x3 part of M, otherwise non-uniform scaling distorts them. Renormalize after interpolation because interpolated normals are no longer unit length.

## 4. Texture mapping
Each vertex has texture coordinates (u, v) in [0, 1]. The rasterizer interpolates them across the triangle, and the fragment shader looks up a color with texture(sampler, uv). For perspective-correct results the interpolation must be done on u/w and 1/w; hardware does this automatically.
Wrap modes: repeat, clamp to edge, mirrored repeat.

## 5. Filtering and mipmaps
- Magnification (texture bigger than screen footprint): nearest or bilinear filtering.
- Minification (texture smaller than the screen footprint) causes aliasing and shimmering. Mipmaps store pre-filtered half-size copies of the texture. Trilinear filtering blends between two mip levels. Anisotropic filtering improves textures seen at grazing angles, at higher cost.
- The mip level is chosen from the screen-space derivatives of the texture coordinates.

## 6. Other texture uses
- Normal mapping: store perturbed normals in a texture to fake fine surface detail.
- Environment mapping: look up reflections from a cube map using the reflection vector.
- Shadow mapping: render depth from the light, then compare depths in the camera pass; watch for shadow acne, fixed with a small depth bias.

## 7. Shaders (GLSL) quick reference
- Vertex shader inputs: attributes such as position, normal, uv. Outputs: gl_Position and varying values.
- Fragment shader inputs: interpolated varyings. Output: the pixel color.
- Uniforms are values that are the same for the whole draw call, such as matrices and light positions.
- Debugging tip: output the normal as a color (normal * 0.5 + 0.5) to see if the normals are correct.
