using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEngine;

public static class ChibiPosedExtractor
{
    static readonly string BundleDir = Path.Combine(Required("ASSETS_DIR"), "chibi", "StreamingAssets", "aa", "WebGL");
    static readonly string OutDir = Required("CHIBI_OUT_DIR");
    static readonly float MovedEpsilon = 1e-4f;

    static string Required(string name)
    {
        string value = Environment.GetEnvironmentVariable(name);
        if (string.IsNullOrEmpty(value))
        {
            throw new InvalidOperationException("[chibi] set the " + name + " environment variable");
        }
        return value;
    }

    [MenuItem("NIKKE/Extract Chibi (Idle Frame 0)")]
    static void Extract()
    {
        var log = new StringBuilder();
        if (!Directory.Exists(BundleDir))
        {
            Debug.Log("[chibi] BUNDLE DIR MISSING: " + BundleDir);
            return;
        }
        Directory.CreateDirectory(OutDir);

        Log(log, "bundle dir : " + BundleDir);
        Log(log, "output dir : " + OutDir);

        var files = Directory.GetFiles(BundleDir, "*.bundle");
        var bundles = new List<KeyValuePair<string, AssetBundle>>();
        foreach (var file in files)
        {
            var fn = Path.GetFileName(file);
            var dot = fn.LastIndexOf('.');
            var id = (dot > 0 ? fn.Substring(0, dot) : fn).Replace("_assets_all", "");
            var ab = AssetBundle.LoadFromFile(file);
            if (ab == null)
            {
                Log(log, "  load FAIL " + id);
                continue;
            }
            bundles.Add(new KeyValuePair<string, AssetBundle>(id, ab));
        }
        Log(log, "loaded " + bundles.Count + " bundles");

        int ok = 0, skip = 0, warn = 0;
        int limit = 0;
        int.TryParse(Environment.GetEnvironmentVariable("CHIBI_LIMIT"), out limit);
        string only = Environment.GetEnvironmentVariable("CHIBI_ONLY") ?? "";
        int processed = 0;
        foreach (var entry in bundles)
        {
            var id = entry.Key;
            if (only.Length > 0 && id != only) continue;
            if (limit > 0 && processed >= limit) break;
            processed++;
            var ab = entry.Value;
            var root = FindRoot(ab);
            if (root == null)
            {
                Log(log, "  " + id + ": no Animator root, skip");
                skip++;
                continue;
            }
            var inst = UnityEngine.Object.Instantiate(root);
            try
            {
                var status = ProcessCharacter(id, ab, inst, log);
                if (status == Status.Ok) ok++;
                else if (status == Status.Warn) warn++;
                else skip++;
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(inst);
            }
        }

        foreach (var entry in bundles)
        {
            if (entry.Value != null) entry.Value.Unload(false);
        }

        var logPath = Path.Combine(OutDir, "extract.log.txt");
        Log(log, string.Format("DONE ok={0} warn={1} skip={2}", ok, warn, skip));
        File.WriteAllText(logPath, log + "log file: " + logPath);
    }

    internal enum Status { Skip, Warn, Ok }

    internal static void Log(StringBuilder log, string line)
    {
        Debug.Log(line);
        log.AppendLine(line);
    }

    internal static GameObject FindRoot(AssetBundle bundle)
    {
        var gos = bundle.LoadAllAssets<GameObject>();
        GameObject byAnimator = null;
        GameObject byName = null;
        foreach (var go in gos)
        {
            if (byAnimator == null && go.GetComponent<Animator>() != null)
            {
                byAnimator = go;
            }
            if (byName == null && go.name.EndsWith("_var") && !go.name.StartsWith("ground"))
            {
                byName = go;
            }
        }
        return byAnimator ?? byName;
    }

    internal static Status ProcessCharacter(
        string id,
        AssetBundle bundle,
        GameObject inst,
        StringBuilder log,
        Func<SkinnedMeshRenderer, bool> includePart = null,
        bool prePosed = false,
        Dictionary<Transform, Matrix4x4> bindRef = null)
    {
        Animator animator = null;
        if (!prePosed)
        {
            animator = inst.GetComponentInChildren<Animator>(true);
            if (animator == null)
            {
                Log(log, "  " + id + ": no Animator on instance, skip");
                return Status.Skip;
            }
        }
        var smrList = inst.GetComponentsInChildren<SkinnedMeshRenderer>(true);
        if (smrList.Length == 0)
        {
            Log(log, "  " + id + ": no SkinnedMeshRenderer, skip");
            return Status.Skip;
        }

        var parts = new List<Part>();
        foreach (var smr in smrList)
        {
            if (includePart != null && !includePart(smr))
            {
                continue;
            }
            var mesh = smr.sharedMesh;
            if (mesh == null) continue;
            var bones = smr.bones != null ? smr.bones : new Transform[0];
            var part = new Part
            {
                smr = smr,
                mesh = mesh,
                bones = bones,
                bindWorld = smr.transform.localToWorldMatrix,
            };
            int n = bones.Length;
            part.bindMat = new Matrix4x4[n];
            part.poseMat = new Matrix4x4[n];
            for (int i = 0; i < n; i++)
            {
                Matrix4x4 reference;
                part.bindMat[i] = prePosed && bindRef != null && bindRef.TryGetValue(bones[i], out reference)
                    ? reference
                    : bones[i].localToWorldMatrix;
            }
            var weights = mesh.boneWeights;
            part.hasWeights = weights != null && weights.Length == mesh.vertexCount;
            part.albedo = AlbedoName(smr);
            parts.Add(part);
        }
        if (parts.Count == 0)
        {
            Log(log, "  " + id + ": no usable SMR/mesh, skip");
            return Status.Skip;
        }
        bool anyWeights = false;
        foreach (var p in parts) anyWeights |= p.hasWeights;
        if (!anyWeights)
        {
            Log(log, "  " + id + ": WARNING no boneWeights found, output will be unskinned (bind)");
        }

        string idleState = prePosed ? "sampled" : DriveToIdleFrame0(animator);
        Log(log, "  " + id + ": state=" + idleState);

        float movedMax = 0f;
        foreach (var part in parts)
        {
            for (int i = 0; i < part.bones.Length; i++)
            {
                part.poseMat[i] = part.bones[i].localToWorldMatrix;
                var a = part.poseMat[i].GetColumn(3);
                var b = part.bindMat[i].GetColumn(3);
                movedMax = Mathf.Max(movedMax, (a - b).magnitude);
            }
        }
        bool moved = movedMax > MovedEpsilon;
        Log(log, string.Format("  {0}: bones moved max {1:E3} ({2})", id, movedMax, moved ? "ok" : "NOT MOVED -> output==bind"));

        var outDir = Path.Combine(OutDir, id);
        Directory.CreateDirectory(outDir);
        var worldPos = new List<Vector3[]>();
        var worldNor = new List<Vector3[]>();
        foreach (var part in parts)
        {
            Vector3[] pos, nor;
            BakeMeshWorld(part, out pos, out nor);
            worldPos.Add(pos);
            worldNor.Add(nor);
            Log(log, "  " + id + ": " + part.mesh.name + " " + pos.Length + " v");
        }
        WriteCombinedObj(outDir, id, parts, worldPos, worldNor);
        Log(log, "  " + id + ": wrote " + id + "_posed.obj (" + parts.Count + " parts)");
        WriteBonesJson(outDir, id, idleState, moved, parts);
        Log(log, "  " + id + ": wrote posed_bones.json");

        if (!moved) return Status.Warn;
        return Status.Ok;
    }

    static string DriveToIdleFrame0(Animator animator)
    {
        animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
        animator.speed = 1f;
        animator.Update(0f);
        var info = animator.GetCurrentAnimatorStateInfo(0);
        animator.Play(info.shortNameHash, 0, 0f);
        animator.Update(0f);
        animator.Update(0f);
        return info.shortNameHash == Animator.StringToHash("idle") ? "idle" : "hash:" + info.fullPathHash;
    }

    static string AlbedoName(SkinnedMeshRenderer smr)
    {
        var mats = smr.sharedMaterials;
        if (mats == null) return "";
        foreach (var property in new[] { "_MainTex", "_BaseMap" })
        {
            foreach (var mat in mats)
            {
                if (mat == null) continue;
                var tex = mat.GetTexture(property);
                if (tex != null) return tex.name.Replace('/', '_').Replace(' ', '_');
            }
        }
        return "";
    }

    static void BakeMeshWorld(Part part, out Vector3[] pos, out Vector3[] nor)
    {
        var baked = new Mesh { name = part.mesh.name + "_baked" };
        part.smr.BakeMesh(baked);
        var tr = part.smr.transform;
        var rigid = Matrix4x4.TRS(tr.position, tr.rotation, Vector3.one);
        var lp = baked.vertices;
        pos = new Vector3[lp.Length];
        for (int i = 0; i < lp.Length; i++) pos[i] = rigid.MultiplyPoint(lp[i]);
        var ln = baked.normals;
        nor = new Vector3[ln.Length];
        for (int i = 0; i < ln.Length; i++)
        {
            var wn = rigid.MultiplyVector(ln[i]);
            nor[i] = wn.sqrMagnitude > 1e-12f ? wn.normalized : ln[i];
        }
        UnityEngine.Object.DestroyImmediate(baked);
    }

    static void WriteCombinedObj(string outDir, string id, List<Part> parts, List<Vector3[]> worldPos, List<Vector3[]> worldNor)
    {
        var sb = new StringBuilder();
        sb.AppendLine("# " + id + " (posed, idle frame 0, LBS baked, world space, x-negated, y-up)");
        sb.AppendLine("o " + id);
        int vertOffset = 0;
        for (int p = 0; p < parts.Count; p++)
        {
            var pos = worldPos[p];
            for (int i = 0; i < pos.Length; i++)
            {
                sb.Append("v ").Append((-pos[i].x).ToString("F6")).Append(' ')
                    .Append(pos[i].y.ToString("F6")).Append(' ')
                    .Append(pos[i].z.ToString("F6")).AppendLine();
            }
            var uv = parts[p].mesh.uv;
            for (int i = 0; i < uv.Length; i++)
            {
                sb.Append("vt ").Append(uv[i].x.ToString("F6")).Append(' ')
                    .Append(uv[i].y.ToString("F6")).AppendLine();
            }
            var nor = worldNor[p];
            for (int i = 0; i < nor.Length; i++)
            {
                sb.Append("vn ").Append((-nor[i].x).ToString("F6")).Append(' ')
                    .Append(nor[i].y.ToString("F6")).Append(' ')
                    .Append(nor[i].z.ToString("F6")).AppendLine();
            }
            for (int sub = 0; sub < parts[p].mesh.subMeshCount; sub++)
            {
                var tris = parts[p].mesh.GetTriangles(sub);
                for (int i = 0; i + 2 < tris.Length; i += 3)
                {
                    int a = tris[i] + 1 + vertOffset;
                    int b = tris[i + 1] + 1 + vertOffset;
                    int c = tris[i + 2] + 1 + vertOffset;
                    sb.Append("f ").Append(a).Append('/').Append(a).Append('/').Append(a)
                        .Append(' ').Append(c).Append('/').Append(c).Append('/').Append(c)
                        .Append(' ').Append(b).Append('/').Append(b).Append('/').Append(b).AppendLine();
                }
            }
            vertOffset += pos.Length;
        }
        File.WriteAllText(Path.Combine(outDir, id + "_posed.obj"), sb.ToString());
    }

    static void WriteBonesJson(string outDir, string id, string idleState, bool moved, List<Part> parts)
    {
        var sb = new StringBuilder();
        sb.AppendLine("{");
        sb.AppendLine("  \"bundle\": \"" + id + "\",");
        sb.AppendLine("  \"idle_state\": \"" + idleState + "\",");
        sb.AppendLine("  \"frame\": 0.0,");
        sb.AppendLine("  \"bones_moved\": " + (moved ? "true" : "false") + ",");
        sb.AppendLine("  \"parts\": [");
        for (int p = 0; p < parts.Count; p++)
        {
            var part = parts[p];
            sb.AppendLine("    { \"mesh\": \"" + part.mesh.name + "\", \"smr\": \"" + part.smr.gameObject.name + "\", \"albedo\": \"" + part.albedo + "\", \"bones\": [");
            for (int i = 0; i < part.bones.Length; i++)
            {
                var comma = (i + 1 < part.bones.Length) ? "," : "";
                sb.Append("      { \"name\": \"").Append(part.bones[i].name)
                    .Append("\", \"world\": [").Append(Mat(part.poseMat[i]))
                    .Append("], \"world_bind\": [").Append(Mat(part.bindMat[i]))
                    .Append("] }").Append(comma).AppendLine();
            }
            var closeComma = (p + 1 < parts.Count) ? "," : "";
            sb.Append("    ] }").Append(closeComma).AppendLine();
        }
        sb.AppendLine("  ]");
        sb.AppendLine("}");
        File.WriteAllText(Path.Combine(outDir, "posed_bones.json"), sb.ToString());
    }

    static string Mat(Matrix4x4 m)
    {
        var vals = new float[]
        {
            m.m00, m.m01, m.m02, m.m03,
            m.m10, m.m11, m.m12, m.m13,
            m.m20, m.m21, m.m22, m.m23,
            m.m30, m.m31, m.m32, m.m33
        };
        var sb = new StringBuilder();
        for (int i = 0; i < vals.Length; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append(vals[i].ToString("F6"));
        }
        return sb.ToString();
    }

    class Part
    {
        public SkinnedMeshRenderer smr;
        public Mesh mesh;
        public Transform[] bones;
        public Matrix4x4 bindWorld;
        public Matrix4x4[] bindMat;
        public Matrix4x4[] poseMat;
        public bool hasWeights;
        public string albedo;
    }
}
