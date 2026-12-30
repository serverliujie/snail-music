import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.file.Files;

/**
 * media3-common 1.9.2 的 Util.getDisplaySize(Display, Point) 直接调用 API 23 才有的
 * Display.getMode()（无 SDK 版本判断），在 Android 5.1 (API 22) 播放选轨时抛 NoSuchMethodError。
 * 这里用 ASM 将其方法体重写为 Display.getRealSize(Point)（API 17 起可用，返回物理屏幕尺寸），
 * 语义与原 Mode.getPhysicalWidth/Height 等价，无需新内部类或额外依赖。
 */
public class PatchUtilDisplay implements Opcodes {
    public static void main(String[] args) throws Exception {
        File jarIn = new File(args[0]);
        File outClass = new File(args[1]);
        ClassReader cr = null;
        byte[] jarBytes = Files.readAllBytes(jarIn.toPath());
        java.util.zip.ZipInputStream zis = new java.util.zip.ZipInputStream(new java.io.ByteArrayInputStream(jarBytes));
        java.util.zip.ZipEntry ze;
        while ((ze = zis.getNextEntry()) != null) {
            if ("androidx/media3/common/util/Util.class".equals(ze.getName())) {
                byte[] b = zis.readAllBytes();
                cr = new ClassReader(b);
                break;
            }
        }
        if (cr == null) throw new IllegalStateException("Util.class not found in " + jarIn);

        ClassWriter cw = new ClassWriter(cr, 0);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                if ("getDisplaySize".equals(name) && "(Landroid/view/Display;Landroid/graphics/Point;)V".equals(desc)) {
                    MethodVisitor m = cw.visitMethod(access, name, desc, sig, ex);
                    m.visitCode();
                    m.visitVarInsn(ALOAD, 0);
                    m.visitVarInsn(ALOAD, 1);
                    m.visitMethodInsn(INVOKEVIRTUAL, "android/view/Display", "getRealSize",
                            "(Landroid/graphics/Point;)V", false);
                    m.visitInsn(RETURN);
                    m.visitMaxs(2, 2);
                    m.visitEnd();
                    return null;
                }
                return super.visitMethod(access, name, desc, sig, ex);
            }
        };
        cr.accept(cv, 0);
        byte[] patched = cw.toByteArray();
        try (FileOutputStream fos = new FileOutputStream(outClass)) {
            fos.write(patched);
        }
        System.out.println("Patched Util.getDisplaySize -> Display.getRealSize (" + patched.length + " bytes)");
    }
}
