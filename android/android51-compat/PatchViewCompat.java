import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodNode;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * 修复 androidx.core 1.18.0 在 Android 5.1 (API 22) 上的崩溃：
 * ViewCompat.getRootWindowInsets(View) -> ViewCompat$Api23Impl.getRootWindowInsets(View)
 * 直接调用 API 23 才有的 View.getRootWindowInsets()，未做 SDK_INT 版本保护。
 * Flutter 引擎 TextInputPlugin.clearTextInputClient() 在清空/收起搜索输入框时调用
 * ViewCompat.getRootWindowInsets，在 API 22 抛 NoSuchMethodError 导致搜索直接闪退。
 *
 * 补丁方式：在两个方法入口插入 SDK_INT < 23 直接返回 null 的分支（高版本逻辑完全不变）。
 * Flutter TextInputPlugin 对返回值先判空（null 时跳过 IME restartInput），语义安全；
 * 同时也与 androidx 旧版本在 API 22 上返回 null 的历史行为一致。
 */
public class PatchViewCompat implements Opcodes {

    private static void prependApi23Guard(MethodNode mn) {
        InsnList guard = new InsnList();
        LabelNode orig = new LabelNode();
        guard.add(new FieldInsnNode(GETSTATIC, "android/os/Build$VERSION", "SDK_INT", "I"));
        guard.add(new IntInsnNode(BIPUSH, 23));
        guard.add(new JumpInsnNode(IF_ICMPGE, orig));
        guard.add(new InsnNode(ACONST_NULL));
        guard.add(new InsnNode(ARETURN));
        guard.add(orig);
        mn.instructions.insert(guard); // 插入到原方法体最前面
        mn.maxStack = Math.max(mn.maxStack, 1);
    }

    private static byte[] patchClass(byte[] in, String expectedInternalName) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(in).accept(cn, 0);
        if (!expectedInternalName.equals(cn.name)) {
            throw new IllegalStateException("unexpected class " + cn.name + " != " + expectedInternalName);
        }
        boolean patched = false;
        for (Object o : cn.methods) {
            MethodNode mn = (MethodNode) o;
            if ("getRootWindowInsets".equals(mn.name)
                    && "(Landroid/view/View;)Landroidx/core/view/WindowInsetsCompat;".equals(mn.desc)) {
                prependApi23Guard(mn);
                patched = true;
            }
        }
        if (!patched) {
            throw new IllegalStateException("getRootWindowInsets(View) not found in " + cn.name);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        File jarIn = new File(args[0]);
        Path outDir = Paths.get(args[1]);
        String[] targets = {
                "androidx/core/view/ViewCompat.class",
                "androidx/core/view/ViewCompat$Api23Impl.class",
        };
        byte[][] found = new byte[targets.length][];
        ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(Files.readAllBytes(jarIn.toPath())));
        ZipEntry ze;
        while ((ze = zis.getNextEntry()) != null) {
            for (int i = 0; i < targets.length; i++) {
                if (targets[i].equals(ze.getName())) {
                    found[i] = zis.readAllBytes();
                }
            }
        }
        for (int i = 0; i < targets.length; i++) {
            if (found[i] == null) {
                throw new IllegalStateException(targets[i] + " not found in " + jarIn);
            }
            String internal = targets[i].substring(0, targets[i].length() - ".class".length());
            byte[] patched = patchClass(found[i], internal);
            Path outFile = outDir.resolve(targets[i]);
            Files.createDirectories(outFile.getParent());
            try (FileOutputStream fos = new FileOutputStream(outFile.toFile())) {
                fos.write(patched);
            }
            System.out.println("Patched " + internal + ".getRootWindowInsets for API22 (" + patched.length + " bytes)");
        }
    }
}
