# CS 4410: Introduction to Computer Graphics - Syllabus (Fall term, fictional demo course)

Instructor: Dr. Demo (demo persona). Teaching assistant: Alex Rivera (demo).
Lectures: Monday and Wednesday, 10:00-11:15, Room 120. Lab: Friday 10:00-11:50, Room 204.
Office hours: Tuesdays 2:00-4:00 pm in Room 204, and Thursdays 11:00 am-12:00 pm on video call.
Course email for non-urgent questions: graphics-course@example.edu (replies within two working days).

## Course description
This course introduces the mathematics and algorithms behind rendering images with a computer. You will learn how a 3D scene is transformed, projected and rasterized, how light is modelled with shading and textures, and how ray tracing produces realistic images. Labs use C++ and OpenGL (version 3.3 core) and a small shader language, GLSL.

## Prerequisites
Linear algebra (vectors, matrices, dot and cross products), programming in C or C++, and data structures. Previous graphics experience is not required.

## Learning outcomes
By the end of the course you should be able to:
1. Represent and combine 3D transformations with 4x4 homogeneous matrices.
2. Explain each stage of the real-time graphics pipeline.
3. Implement Phong shading and texture mapping in GLSL shaders.
4. Write a basic ray tracer with shadows and reflections.
5. Discuss trade-offs between rasterization and ray tracing.

## Weekly schedule
| Week | Topic | Reading / due |
|---|---|---|
| 1 | Course overview, coordinate systems, vectors and matrices review | Lab 0 (setup) |
| 2 | Transformations: translate, rotate, scale; homogeneous coordinates | |
| 3 | Viewing and projection: camera, perspective and orthographic | Assignment 1 out |
| 4 | The graphics pipeline and rasterization | |
| 5 | Visibility: z-buffer, clipping, back-face culling | Assignment 1 due |
| 6 | Lighting and Phong shading | |
| 7 | Texture mapping, mipmaps, filtering | Assignment 2 out |
| 8 | Midterm exam (closed book except one handwritten A4 sheet; covers weeks 1-7) | Midterm |
| 9 | Shaders and the programmable pipeline | Assignment 2 due |
| 10 | Ray tracing basics: rays, intersections, shadows | Assignment 3 out |
| 11 | Reflection, refraction, acceleration structures (BVH) | |
| 12 | Global illumination, the rendering equation, path tracing intro | Assignment 3 due |
| 13 | Curves and surfaces, animation basics | Project proposal due |
| 14 | Modern topics: real-time ray tracing, neural rendering, Gaussian splatting | |
| 15 | Project presentations and review | Final project due |
Final exam: during the university exam period; covers the whole course with extra weight on weeks 8-14.

## Grading
Assignments (3, equal weight): 30%. Labs (weekly, completion-based): 10%. Midterm: 20%. Final project: 15%. Final exam: 25%.
Grade scale: A 90-100, B 80-89, C 70-79, D 60-69, F below 60. There is no curve guaranteed; the scale may only be adjusted in students' favour.

## Late work policy
Assignments lose 10 percent of the available marks per day late, for up to 5 days. After 5 days they receive zero. Each student has two penalty-free "grace days" for the whole term, which can be split across assignments. Labs cannot be submitted late. Extensions are granted only by the instructor, not by the AI assistant, and normally need a request before the deadline.

## Collaboration and academic integrity
You may discuss ideas with classmates, but all code you submit must be your own. Copying code from the internet or another student, or submitting AI-generated code without declaring it, counts as an academic integrity violation. Allowed AI use: asking for explanations of concepts. Cases of suspected violations are handled by the instructor and the department, not by the AI assistant.

## Software and equipment
OpenGL 3.3-capable computer, C++17 compiler, CMake, and the GLFW and GLM libraries. Lab machines in Room 204 already have everything installed.

## Accommodations
Students with documented accommodations should contact the instructor privately in the first two weeks. The AI assistant cannot approve accommodations.

## About the AI assistant
The course has an AI assistant that speaks in the instructor's voice, available at any time to answer questions about the course material. It is an AI, it can make mistakes, and it answers only from course material. It cannot discuss grades, extensions, accommodations or personal matters; those go to the real instructor.
