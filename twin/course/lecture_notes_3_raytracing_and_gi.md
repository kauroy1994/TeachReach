# Lecture notes 3: Ray tracing and global illumination

## 1. The basic idea
Instead of projecting triangles onto the screen, ray tracing shoots a ray from the camera through each pixel and finds the nearest object it hits. A ray is r(t) = o + t * d, with origin o, direction d and t >= 0. Color is then computed at the hit point, and extra rays can be shot to find shadows, reflections and refractions.

## 2. Ray-sphere intersection
Substitute the ray into the sphere equation |p - c|^2 = R^2. This gives a quadratic a t^2 + b t + c0 = 0. The discriminant tells us the number of hits: negative means a miss, zero means a tangent hit, positive means two hits. Use the smallest positive t.

## 3. Ray-triangle intersection
The Moller-Trumbore algorithm solves for the ray parameter t and barycentric coordinates (u, v) at once. The hit is inside the triangle when u >= 0, v >= 0 and u + v <= 1.

## 4. Whitted-style ray tracing
At each hit:
1. Local shading with Phong, using a shadow ray to each light; if the shadow ray hits something before reaching the light, that light is skipped.
2. Reflection: shoot a ray in the mirror direction, scaled by the reflectivity.
3. Refraction: shoot a ray using Snell's law, n1 sin(theta1) = n2 sin(theta2); total internal reflection happens when the sine would be greater than 1.
Limit recursion depth (for example 5 bounces) to stop infinite loops. A common bug is "shadow acne": start shadow and secondary rays slightly offset from the surface (epsilon) so a surface does not shadow itself.

## 5. Acceleration structures
Testing every ray against every triangle costs O(N) per ray. A bounding volume hierarchy (BVH) groups triangles in a tree of bounding boxes, so a ray only tests the boxes it crosses, which gives about O(log N). Other structures: uniform grids, kd-trees. BVHs are the standard choice because they can be rebuilt or refit quickly for moving objects and are what GPU ray tracing hardware uses.

## 6. Rasterization vs ray tracing
- Rasterization: very fast, GPU pipelines are optimized for it, but effects like accurate reflections, soft shadows and global illumination need tricks (shadow maps, screen-space methods).
- Ray tracing: physically natural for reflections, refractions and shadows, and handles complex lighting, but costs more per pixel. Modern games combine both: rasterize the main view, then use ray tracing for reflections or shadows.

## 7. The rendering equation and path tracing
The rendering equation says the light leaving a point in a direction equals the light it emits plus the integral over the hemisphere of incoming light times the surface reflectance (BRDF) times cos(theta). It is solved with Monte Carlo integration: path tracing shoots many random paths per pixel and averages them. The result is noisy at low sample counts and converges as the number of samples increases. Noise falls with the square root of the sample count, so four times more samples halves the noise. Denoising filters are used in practice.

## 8. Anti-aliasing
Shoot several rays per pixel, jittered inside the pixel, and average them. Supersampling is expensive; adaptive sampling spends more rays where pixels differ.

## 9. Newer topics (week 14 preview)
- Real-time ray tracing hardware (RT cores) accelerates BVH traversal and triangle tests.
- Neural rendering, such as NeRF, learns a scene from photos.
- 3D Gaussian splatting represents a scene as many 3D Gaussians that are rasterized very fast; it is used for photoreal captures and even for animatable head avatars.
