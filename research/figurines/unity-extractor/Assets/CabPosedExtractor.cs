using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEngine;

public static class CabPosedExtractor
{
    static readonly string CabDir = Required("CAB_BUNDLE_DIR");
    static readonly string PatchedDir = Path.Combine(Required("CAB_BUNDLE_DIR"), ".patched");
    static readonly string OutDir = Required("CHIBI_OUT_DIR");
    static readonly string WebGlBundle = Path.Combine(Required("ASSETS_DIR"), "chibi", "StreamingAssets", "aa", "WebGL", "c043_00_assets_all.bundle");

    static string Required(string name)
    {
        string value = Environment.GetEnvironmentVariable(name);
        if (string.IsNullOrEmpty(value))
        {
            throw new InvalidOperationException("[cab] set the " + name + " environment variable");
        }
        return value;
    }

    [MenuItem("NIKKE/Extract CAB (Clip Frame 0)")]
    static void Extract()
    {
        var log = new StringBuilder();
        Directory.CreateDirectory(OutDir);
        Directory.CreateDirectory(PatchedDir);
        ChibiPosedExtractor.Log(log, "cab dir : " + CabDir);
        ChibiPosedExtractor.Log(log, "patched : " + PatchedDir);
        ChibiPosedExtractor.Log(log, "output  : " + OutDir);

        var excludeRaw = Environment.GetEnvironmentVariable("CAB_EXCLUDE") ?? "";
        var excluded = new HashSet<string>();
        foreach (var part in excludeRaw.Split(',', StringSplitOptions.RemoveEmptyEntries))
        {
            excluded.Add(part.Trim());
        }
        var timeRaw = Environment.GetEnvironmentVariable("CAB_TIME") ?? "";
        var sampleTime = 0.01f;
        if (timeRaw.Length > 0 && float.TryParse(timeRaw, NumberStyles.Float, CultureInfo.InvariantCulture, out var parsedTime))
        {
            sampleTime = parsedTime;
        }
        Func<SkinnedMeshRenderer, bool> includePart = null;
        if (excluded.Count > 0)
        {
            includePart = smr =>
            {
                var mesh = smr.sharedMesh;
                return !excluded.Contains(smr.gameObject.name) && (mesh == null || !excluded.Contains(mesh.name));
            };
        }

        var originals = new List<AssetBundle>();
        foreach (var file in Directory.GetFiles(CabDir, "CAB-*.bundle"))
        {
            if (!IsComplete(file, log))
            {
                continue;
            }
            var ab = AssetBundle.LoadFromFile(file);
            if (ab == null)
            {
                ChibiPosedExtractor.Log(log, "  load FAIL " + Path.GetFileName(file));
                continue;
            }
            originals.Add(ab);
        }
        ChibiPosedExtractor.Log(log, "loaded " + originals.Count + " original bundles");

        var clipName = Environment.GetEnvironmentVariable("CAB_CLIP") ?? "";
        AssetBundle clipBundle = null;
        var clipFiles = clipName.Length > 0
            ? Directory.GetFiles(PatchedDir, "*." + clipName + ".bundle")
            : Directory.GetFiles(PatchedDir, "*.idle.bundle");
        if (clipFiles.Length > 0)
        {
            clipBundle = AssetBundle.LoadFromFile(clipFiles[0]);
            if (clipBundle == null)
            {
                ChibiPosedExtractor.Log(log, "  load FAIL " + clipFiles[0]);
            }
        }
        else
        {
            ChibiPosedExtractor.Log(log, "  no " + (clipName.Length > 0 ? clipName : "idle") + " variant in " + PatchedDir);
        }

        var webGl = AssetBundle.LoadFromFile(WebGlBundle);
        if (webGl == null)
        {
            ChibiPosedExtractor.Log(log, "webgl provider load FAIL " + WebGlBundle);
            return;
        }
        var webGlNames = webGl.GetAllAssetNames();
        var webGlMain = webGlNames != null && webGlNames.Length > 0 ? webGl.LoadAsset(webGlNames[0]) as GameObject : null;
        var webGlInst = webGlMain != null ? UnityEngine.Object.Instantiate(webGlMain) : null;
        var webGlAn = webGlInst != null ? webGlInst.GetComponentInChildren<Animator>(true) : null;
        var baseController = webGlAn != null ? webGlAn.runtimeAnimatorController : null;
        ChibiPosedExtractor.Log(log, "webgl main inst=" + (webGlInst != null) + " base=" + (baseController != null ? baseController.name : "null"));

        var id = "";
        AnimationClip clip = null;
        if (clipBundle != null)
        {
            var names = clipBundle.GetAllAssetNames();
            clip = clipBundle.LoadAsset(names[0]) as AnimationClip;
            if (clip != null && clipName.Length == 0)
            {
                id = clip.name.Substring(0, clip.name.Length - "_idle".Length);
            }
        }
        GameObject varGo = null;
        for (var oi = 0; oi < originals.Count; oi++)
        {
            var ab = originals[oi];
            var names = ab.GetAllAssetNames();
            if (names == null || names.Length == 0) continue;
            var main = ab.LoadAsset(names[0]);
            ChibiPosedExtractor.Log(log, "  main " + names[0] + " -> " + (main != null ? main.GetType().Name + " '" + main.name + "'" : "null"));
            if (main is GameObject go && go.name.EndsWith("_var") && varGo == null)
            {
                varGo = go;
            }
        }
        if (varGo != null)
        {
            id = varGo.name.Substring(0, varGo.name.Length - "_var".Length);
        }
        var outId = Environment.GetEnvironmentVariable("CAB_OUT_ID") ?? "";
        if (outId.Length > 0)
        {
            id = outId;
        }
        else if (clipName.Length > 0)
        {
            id = clipName;
        }
        if (clip != null)
        {
            var expected = clipName.Length > 0 ? clipName : id + "_idle";
            if (clip.name != expected)
            {
                ChibiPosedExtractor.Log(log, "  clip " + clip.name + " does not match expected " + expected);
            }
        }

        ChibiPosedExtractor.Log(log, "root   = " + (varGo != null ? varGo.name : "null"));
        ChibiPosedExtractor.Log(log, "clip   = " + (clip != null ? clip.name + " len=" + clip.length : "null"));
        ChibiPosedExtractor.Log(log, "base   = " + (baseController != null ? baseController.name : "null"));

        var status = ChibiPosedExtractor.Status.Skip;
        var inst = varGo != null ? UnityEngine.Object.Instantiate(varGo) : null;
        try
        {
            if (inst == null || clip == null)
            {
                ChibiPosedExtractor.Log(log, "  " + id + ": missing root or clip, skip");
            }
            else
            {
                var bindRef = new Dictionary<Transform, Matrix4x4>();
                foreach (var transform in inst.GetComponentsInChildren<Transform>(true))
                {
                    bindRef[transform] = transform.localToWorldMatrix;
                }
                var preAnim = inst.GetComponentInChildren<Animator>(true);
                ChibiPosedExtractor.Log(log, "  pre avatar=" + (preAnim != null && preAnim.avatar != null ? preAnim.avatar.name : "null"));
                if (preAnim != null && baseController != null)
                {
                    preAnim.runtimeAnimatorController = baseController;
                    preAnim.enabled = true;
                    preAnim.Play(2098839770);
                    for (var step = 0; step < 10; step++)
                    {
                        preAnim.Update(0.05f);
                    }
                    ChibiPosedExtractor.Log(log, "  warmed up with " + baseController.name);
                }
                foreach (var animator in inst.GetComponentsInChildren<Animator>(true))
                {
                    animator.enabled = false;
                }
                var animComp = inst.GetComponentInChildren<Animation>(true);
                if (animComp != null)
                {
                    UnityEngine.Object.DestroyImmediate(animComp);
                }
                clip.SampleAnimation(inst, sampleTime);
                ChibiPosedExtractor.Log(log, "  SampleAnimation applied on " + inst.name + " at " + sampleTime + "s");
                status = ChibiPosedExtractor.ProcessCharacter(id, null, inst, log, includePart, true, bindRef);
            }
        }
        finally
        {
            if (inst != null) UnityEngine.Object.DestroyImmediate(inst);
        }

        if (webGlInst != null) UnityEngine.Object.DestroyImmediate(webGlInst);
        foreach (var ab in originals) ab.Unload(false);
        if (clipBundle != null) clipBundle.Unload(false);
        if (webGl != null) webGl.Unload(false);

        var logPath = Path.Combine(OutDir, "extract_cab.log.txt");
        ChibiPosedExtractor.Log(log, "DONE " + id + " status=" + status);
        File.WriteAllText(logPath, log + "log file: " + logPath);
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
}
