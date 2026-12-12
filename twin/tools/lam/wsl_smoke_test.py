"""Smoke test for the LAM environment in WSL: imports + one GPU call per CUDA extension.
Usage (WSL): source ~/lam/env.sh && python <twin>/tools/lam/wsl_smoke_test.py
"""
import importlib, math, traceback
import torch

def check(name, fn):
    try:
        r = fn()
        print(f"[ok]   {name}" + (f": {r}" if r else ""))
    except Exception as e:
        print(f"[FAIL] {name}: {type(e).__name__}: {str(e)[:200]}")

dev = "cuda"
check("torch", lambda: f"{torch.__version__} on {torch.cuda.get_device_name(0)}")
for m in ["numpy", "chumpy", "tensorflow", "jax", "fdlite", "transformers", "diffusers", "pymcubes" if False else "mcubes",
          "trimesh", "cv2", "omegaconf", "tyro"]:
    check(f"import {m}", lambda m=m: getattr(importlib.import_module(m), "__version__", ""))

def knn():
    from simple_knn._C import distCUDA2
    pts = torch.rand(1000, 3, device=dev)
    d = distCUDA2(pts)
    return f"distCUDA2 mean {d.mean().item():.5f}"
check("simple_knn", knn)

def nvdr():
    import nvdiffrast.torch as dr
    ctx = dr.RasterizeCudaContext()
    pos = torch.tensor([[[-0.8, -0.8, 0, 1], [0.8, -0.8, 0, 1], [0, 0.8, 0, 1]]], device=dev)
    tri = torch.tensor([[0, 1, 2]], dtype=torch.int32, device=dev)
    rast, _ = dr.rasterize(ctx, pos, tri, resolution=[64, 64])
    return f"covered pixels {(rast[..., 3] > 0).sum().item()}"
check("nvdiffrast (CUDA rasterizer)", nvdr)

def gs():
    from diff_gaussian_rasterization import GaussianRasterizationSettings, GaussianRasterizer
    n, H, W = 500, 64, 64
    fov = math.radians(60); tan = math.tan(fov / 2)
    view = torch.eye(4, device=dev); view[2, 3] = 3.0
    znear, zfar = 0.01, 100.0
    proj = torch.zeros(4, 4, device=dev)
    proj[0, 0] = 1 / tan; proj[1, 1] = 1 / tan; proj[3, 2] = 1.0
    proj[2, 2] = zfar / (zfar - znear); proj[2, 3] = -(zfar * znear) / (zfar - znear)
    viewT, full = view.T.contiguous(), (proj @ view).T.contiguous()
    s = GaussianRasterizationSettings(image_height=H, image_width=W, tanfovx=tan, tanfovy=tan,
                                      bg=torch.zeros(3, device=dev), scale_modifier=1.0, viewmatrix=viewT,
                                      projmatrix=full, sh_degree=0, campos=torch.zeros(3, device=dev),
                                      prefiltered=False, debug=False)
    means = (torch.rand(n, 3, device=dev) - 0.5)
    out = GaussianRasterizer(s)(means3D=means, means2D=torch.zeros_like(means), shs=None,
                                colors_precomp=torch.rand(n, 3, device=dev), opacities=torch.full((n, 1), 0.8, device=dev),
                                scales=torch.full((n, 3), 0.03, device=dev),
                                rotations=torch.tensor([[1.0, 0, 0, 0]], device=dev).repeat(n, 1), cov3D_precomp=None)
    img = out[0] if isinstance(out, tuple) else out
    return f"image {tuple(img.shape)}, mean {img.mean().item():.4f}"
check("diff_gaussian_rasterization", gs)

def p3d():
    import pytorch3d
    from pytorch3d.ops import knn_points
    a = torch.rand(1, 100, 3, device=dev)
    return f"{pytorch3d.__version__}, knn ok {knn_points(a, a, K=2).dists.shape}"
check("pytorch3d", p3d)

def fb():
    import sys; sys.path.insert(0, "external/landmark_detection")
    from FaceBoxesV2.utils.nms.cpu_nms import cpu_nms
    import numpy as np
    return f"cpu_nms kept {len(cpu_nms(np.array([[0,0,10,10,0.9],[1,1,10,10,0.8]], dtype=np.float32), 0.3))}"
check("FaceBoxes cpu_nms", fb)
