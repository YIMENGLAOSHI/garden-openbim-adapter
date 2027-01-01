# GAI-010A — IFC4 tessellated mesh export

Adds a deterministic mesh geometry backend using IFC4 `IfcCartesianPointList3D` and `IfcTriangulatedFaceSet`, represented as a `Body/Tessellation` shape representation.

## Transform and units
- `transform_4x4` is interpreted as row-major and applied to column-vector points in the payload's declared unit.
- The transformed coordinates are then converted to metres (m, mm, cm, ft, in).
- Unknown units, malformed/non-affine/singular transforms and non-finite values block export.
- A negative linear determinant reverses triangle winding to preserve orientation.

## Mesh semantics
- Triangle indices are converted from zero-based payload indices to IFC's one-based CoordIndex.
- Degenerate triangles are rejected; no welding, triangulation, repair or quantization is performed.
- Open or non-manifold meshes may be represented as tessellated surface geometry, but `Closed` is false. This is not a solid-body or watertightness claim.
- `Closed=true` is emitted only when each undirected edge has exactly two oppositely directed incident faces.

## Scope boundary
This backend creates IFC tessellated geometry. It does not establish element semantics, structural role, load transfer, code compliance or fabrication readiness. Full IFC read-back comparison is the separate GAI-010B gate.
