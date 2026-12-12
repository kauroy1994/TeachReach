# Lecture notes 1: Transformations and the graphics pipeline

## 1. Why homogeneous coordinates
A 3D point (x, y, z) is written as (x, y, z, 1) so that translation, as well as rotation and scaling, can be done with a single 4x4 matrix multiplication. Directions (such as normals or light directions) use w = 0, so translation does not affect them. After projection, we divide by w to get ordinary coordinates; this is called the perspective divide.

## 2. Basic transformations
- Translation by (tx, ty, tz) puts tx, ty, tz in the last column of the 4x4 identity matrix.
- Scaling by (sx, sy, sz) puts sx, sy, sz on the diagonal.
- Rotation about the z axis by angle theta uses cos(theta) and sin(theta) in the upper-left 2x2 block: [cos -sin; sin cos].
- Rotations about x and y are similar. Rotation matrices are orthogonal, so the inverse is the transpose.

## 3. Order of transformations
Matrix multiplication is not commutative. With column vectors, M = T * R * S means the point is scaled first, then rotated, then translated, because the matrix nearest the point is applied first. A common mistake in Assignment 1 is multiplying in the wrong order, so the object orbits the origin instead of spinning in place.

## 4. The model-view-projection chain
1. Model matrix: object space to world space.
2. View matrix: world space to camera (eye) space; it is the inverse of the camera's own transform.
3. Projection matrix: eye space to clip space (perspective or orthographic).
4. Perspective divide: clip space to normalized device coordinates (NDC), a cube from -1 to 1 in OpenGL.
5. Viewport transform: NDC to window pixels.
In shaders this is usually written gl_Position = P * V * M * vec4(position, 1.0).

## 5. Perspective projection
A perspective projection is defined by the vertical field of view, the aspect ratio, and the near and far planes. Objects farther away appear smaller because x and y are divided by the depth. Choose the near plane as large as you can: depth precision is non-linear and is best close to the near plane, so a very small near value causes z-fighting far away.

## 6. The real-time graphics pipeline
1. Vertex processing (vertex shader): transform each vertex, pass attributes along.
2. Primitive assembly and clipping: build triangles, discard or cut those outside the view volume.
3. Rasterization: find which pixels each triangle covers and interpolate attributes with barycentric coordinates.
4. Fragment processing (fragment shader): compute the color of each fragment.
5. Per-fragment tests and blending: depth test, stencil test, blending, then write to the framebuffer.

## 7. Visibility with the z-buffer
The z-buffer stores the depth of the nearest surface drawn at each pixel. A new fragment is kept only if it is closer than the stored depth. It is simple and fast, but it cannot handle transparency correctly without sorting, because it only keeps one depth per pixel. Back-face culling skips triangles that face away from the camera; with counter-clockwise winding as front faces, a triangle whose projected vertices are clockwise is culled.

## 8. Common bugs
- Black screen: object outside the view volume, wrong matrix order, or the camera inside the object.
- Mirror-image or inside-out model: wrong winding order or negative scale.
- Flickering surfaces: z-fighting; increase the near plane or use a higher-precision depth buffer.
