# Spike 0: резултат (2026-11-22)

Машина: Quest 3 през Virtual Desktop, runtime **VirtualDesktopXR v1.1.0** (VDXR).
Инструмент: `layer/tools/xr_probe.py` (директно през openxr_loader.dll).

## Извод
`XR_FB_passthrough` **НЕ** се предлага от VDXR. Пасстру слой с геометрия през OpenXR разширение не е възможен.
Основният път става: **OpenXR API layer рисува 3D меш в цвят на chroma key (магента), а Virtual Desktop
(VR Passthrough + chroma key) пробива пасстру там.** Мешът е стерео-коректен, затова има паралакс.

## Наличното, което ни трябва
- Графика: `XR_KHR_D3D11_enable`, `XR_KHR_D3D12_enable` (+ OpenGL, Vulkan).
- `XR_EXT_local_floor` (пространство за закотвяне), `XR_KHR_composition_layer_depth`.
- Ръце: `XR_EXT_hand_tracking` (за етап 2: позиции на стави).
- Няма: `XR_FB_passthrough`, `XR_FB_spatial_entity`/anchors, `XR_FB_triangle_mesh`.

## Вече заредени API слоеве (нашият ще е още един, редът ще има значение)
- XR_APILAYER_FREDEMMOTT_OpenKneeboard
- XR_APILAYER_NLSG_nextlevelfps
- XR_APILAYER_VIRTUALDESKTOP_oculus_compatibility

## Отворени рискове
1. Качество на ръба при chroma key: VD пробива цвета на хедсета след видео компресия, ръбовете могат да имат розов ореол.
   Смекчаване: твърд ръб (alpha test, без антиалиасинг), настройка на tolerance в VD.
2. Без spatial anchors: позата се закотвя към LOCAL_FLOOR/STAGE и към док на контролер (вж. PROJECT.md).
3. Нужен е D3D11 рендер вътре в слоя (swapchain + шейдър), т.е. C++ компилатор (MSVC).
