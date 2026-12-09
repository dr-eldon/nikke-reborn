using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEngine;

public static class CabClipSurvey
{
    static string Required(string name)
    {
        string value = Environment.GetEnvironmentVariable(name);
        if (string.IsNullOrEmpty(value))
        {
            throw new InvalidOperationException("[survey] set the " + name + " environment variable");
        }
        return value;
    }

    [MenuItem("NIKKE/Survey CAB Clips")]
    static void Survey()
    {
        var log = new StringBuilder();
        var cabDir = Required("CAB_BUNDLE_DIR");
        var outDir = Required("CHIBI_OUT_DIR");
        Directory.CreateDirectory(outDir);
        var webGlPath = Path.Combine(Required("ASSETS_DIR"), "chibi", "StreamingAssets", "aa", "WebGL", "c043_00_assets_all.bundle");

        var files = new List<string>();
        files.AddRange(Directory.GetFiles(cabDir, "CAB-*.bundle"));
        var patchedDir = Path.Combine(cabDir, ".patched");
        if (Directory.Exists(patchedDir))
        {
            files.AddRange(Directory.GetFiles(patchedDir, "*.bundle"));
        }

        var bundles = new List<AssetBundle>();
        foreach (var file in files)
        {
            if (!IsComplete(file, log))
            {
                continue;
            }
            var bundle = AssetBundle.LoadFromFile(file);
            if (bundle == null)
            {
                ChibiPosedExtractor.Log(log, "  load FAIL " + Path.GetFileName(file));
                continue;
            }
            bundles.Add(bundle);
        }

        GameObject root = null;
        var clips = new List<AnimationClip>();
        foreach (var bundle in bundles)
        {
            var names = bundle.GetAllAssetNames();
            if (names == null) continue;
            foreach (var name in names)
            {
                var asset = bundle.LoadAsset(name);
                var go = asset as GameObject;
                if (go != null && root == null && go.name.EndsWith("_var") && !go.name.StartsWith("ground"))
                {
                    root = go;
                }
                var clip = asset as AnimationClip;
                if (clip != null)
                {
                    clips.Add(clip);
                }
            }
        }
        var unique = new List<AnimationClip>();
        var seen = new HashSet<string>();
        foreach (var clip in clips)
        {
            if (clip != null && seen.Add(clip.name))
            {
                unique.Add(clip);
            }
        }
        clips = unique;
        clips.Sort((first, second) => string.Compare(first.name, second.name, StringComparison.Ordinal));

        var id = root != null && root.name.EndsWith("_var")
            ? root.name.Substring(0, root.name.Length - 4)
            : (root != null ? root.name : "unknown");
        ChibiPosedExtractor.Log(log, "cab dir : " + cabDir);
        ChibiPosedExtractor.Log(log, "root    = " + (root != null ? root.name : "null"));
        ChibiPosedExtractor.Log(log, "clips   = " + clips.Count);
        foreach (var clip in clips)
        {
            ChibiPosedExtractor.Log(log, "  clip " + clip.name + " len=" + clip.length.ToString("0.###"));
        }

        if (root == null || clips.Count == 0)
        {
            ChibiPosedExtractor.Log(log, "missing root or clips, abort");
            Write(log, outDir, "unknown");
            return;
        }

        var instance = UnityEngine.Object.Instantiate(root);
        try
        {
            var webGl = AssetBundle.LoadFromFile(webGlPath);
            if (webGl != null)
            {
                var webGlNames = webGl.GetAllAssetNames();
                GameObject webGlMain = null;
                if (webGlNames != null && webGlNames.Length > 0)
                {
                    webGlMain = webGl.LoadAsset(webGlNames[0]) as GameObject;
                }
                GameObject webGlInst = webGlMain != null ? UnityEngine.Object.Instantiate(webGlMain) : null;
                Animator webGlAn = webGlInst != null ? webGlInst.GetComponentInChildren<Animator>(true) : null;
                var controller = webGlAn != null ? webGlAn.runtimeAnimatorController : null;
                var animator = instance.GetComponentInChildren<Animator>(true);
                if (animator != null && controller != null)
                {
                    animator.runtimeAnimatorController = controller;
                    animator.enabled = true;
                    animator.Play(2098839770);
                    for (var step = 0; step < 10; step++)
                    {
                        animator.Update(0.05f);
                    }
                    ChibiPosedExtractor.Log(log, "warmed up with " + controller.name);
                }
                if (webGlInst != null) UnityEngine.Object.DestroyImmediate(webGlInst);
                webGl.Unload(false);
            }
            else
            {
                ChibiPosedExtractor.Log(log, "webgl provider load FAIL " + webGlPath);
            }
            foreach (var animator in instance.GetComponentsInChildren<Animator>(true))
            {
                animator.enabled = false;
            }
            var legacy = instance.GetComponentInChildren<Animation>(true);
            if (legacy != null) UnityEngine.Object.DestroyImmediate(legacy);

            var renderers = instance.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            var bones = FindBones(instance);

            foreach (var clip in clips)
            {
                var length = clip.length;
                ChibiPosedExtractor.Log(log, "clip " + clip.name + " len=" + length.ToString("0.###"));
                foreach (var fraction in new[] { 0.0f, 0.25f, 0.5f, 0.75f })
                {
                    var time = length * fraction;
                    clip.SampleAnimation(instance, time);
                    ChibiPosedExtractor.Log(log, string.Format("  t={0:0.###}", time));
                    foreach (var smr in renderers)
                    {
                        var bounds = BakeBounds(smr);
                        var mesh = smr.sharedMesh != null ? smr.sharedMesh.name : "?";
                        ChibiPosedExtractor.Log(log, string.Format(
                            "    {0} [{1}] active={2} enabled={3} center=({4:0.###},{5:0.###},{6:0.###}) size=({7:0.###},{8:0.###},{9:0.###}) ymin={10:0.###}",
                            smr.gameObject.name, mesh,
                            smr.gameObject.activeInHierarchy, smr.enabled,
                            bounds.center.x, bounds.center.y, bounds.center.z,
                            bounds.size.x, bounds.size.y, bounds.size.z,
                            bounds.min.y));
                    }
                    foreach (var entry in bones)
                    {
                        var position = entry.Value.position;
                        ChibiPosedExtractor.Log(log, string.Format("    bone {0} y={1:0.###} z={2:0.###}", entry.Key, position.y, position.z));
                    }
                }
            }
        }
        finally
        {
            UnityEngine.Object.DestroyImmediate(instance);
            foreach (var bundle in bundles) bundle.Unload(false);
        }

        Write(log, outDir, id);
    }

    static bool IsComplete(string file, StringBuilder log)
    {
        var bytes = File.ReadAllBytes(file);
        if (bytes.Length < 0x26)
        {
            ChibiPosedExtractor.Log(log, "  truncated (short) " + Path.GetFileName(file));
            return false;
        }
        var declared = 0L;
        for (int i = 0; i < 8; i++)
        {
            declared = (declared << 8) | bytes[0x1E + i];
        }
        if (bytes.Length < declared)
        {
            ChibiPosedExtractor.Log(log, "  truncated " + Path.GetFileName(file) + " " + bytes.Length + " < " + declared);
            return false;
        }
        return true;
    }

    static Dictionary<string, Transform> FindBones(GameObject instance)
    {
        var wanted = new[] { "Bip001 Pelvis", "Bip001 Head", "Bip001 L Foot", "Bip001 R Foot", "Dummy001_root" };
        var found = new Dictionary<string, Transform>();
        foreach (var transform in instance.GetComponentsInChildren<Transform>(true))
        {
            if (Array.IndexOf(wanted, transform.name) >= 0 && !found.ContainsKey(transform.name))
            {
                found[transform.name] = transform;
            }
        }
        return found;
    }

    static Bounds BakeBounds(SkinnedMeshRenderer smr)
    {
        var baked = new Mesh { name = (smr.sharedMesh != null ? smr.sharedMesh.name : "part") + "_survey" };
        smr.BakeMesh(baked);
        var rigid = Matrix4x4.TRS(smr.transform.position, smr.transform.rotation, Vector3.one);
        var min = new Vector3(float.MaxValue, float.MaxValue, float.MaxValue);
        var max = new Vector3(float.MinValue, float.MinValue, float.MinValue);
        foreach (var vertex in baked.vertices)
        {
            var world = rigid.MultiplyPoint(vertex);
            min = Vector3.Min(min, world);
            max = Vector3.Max(max, world);
        }
        UnityEngine.Object.DestroyImmediate(baked);
        return new Bounds((min + max) * 0.5f, max - min);
    }

    static void Write(StringBuilder log, string outDir, string id)
    {
        var logPath = Path.Combine(outDir, id + "_clip_survey.log");
        ChibiPosedExtractor.Log(log, "log file: " + logPath);
        File.WriteAllText(logPath, log.ToString());
    }
}