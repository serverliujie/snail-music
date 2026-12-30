import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.file.*;
import java.util.jar.*;

public class PatchNCB implements org.objectweb.asm.Opcodes {
  public static void main(String[] args) throws Exception {
    String jarInPath = args[0];
    String classOutPath = args[1];
    byte[] original;
    try (JarFile jf = new JarFile(jarInPath)) {
      JarEntry e = jf.getJarEntry("androidx/core/app/NotificationCompatBuilder.class");
      original = jf.getInputStream(e).readAllBytes();
    }
    ClassReader cr = new ClassReader(original);
    ClassNode cn = new ClassNode();
    cr.accept(cn, 0);

    String util = "androidx/core/app/Android51CompatUtil";
    for (MethodNode mn : cn.methods) {
      if (mn.name.equals("<init>")) {
        for (AbstractInsnNode ins : mn.instructions.toArray()) {
          if (ins instanceof MethodInsnNode) {
            MethodInsnNode m = (MethodInsnNode) ins;
            if (m.owner.equals("androidx/core/graphics/drawable/IconCompat")
                && m.name.equals("toIcon")
                && m.desc.equals("(Landroid/content/Context;)Landroid/graphics/drawable/Icon;")) {
              mn.instructions.set(m, new MethodInsnNode(INVOKESTATIC, util,
                  "largeIconToBitmapOrIcon",
                  "(Landroidx/core/graphics/drawable/IconCompat;Landroid/content/Context;)Ljava/lang/Object;", false));
            } else if (m.owner.equals("android/app/Notification$Builder")
                && m.name.equals("setLargeIcon")) {
              mn.instructions.set(m, new MethodInsnNode(INVOKESTATIC, util,
                  "setLargeIconCompat",
                  "(Landroid/app/Notification$Builder;Ljava/lang/Object;)Landroid/app/Notification$Builder;", false));
            } else if (m.owner.equals("android/app/Notification$Builder")
                && m.name.equals("setSmallIcon")
                && m.desc.equals("(Landroid/graphics/drawable/Icon;)Landroid/app/Notification$Builder;")) {
              AbstractInsnNode p = m.getPrevious();
              while (p != null && (p.getType() == AbstractInsnNode.FRAME || p.getType() == AbstractInsnNode.LABEL || p.getType() == AbstractInsnNode.LINE)) {
                p = p.getPrevious();
              }
              if (p != null && p.getOpcode() == CHECKCAST) {
                mn.instructions.remove(p);
              }
              mn.instructions.set(m, new MethodInsnNode(INVOKESTATIC, util,
                  "setSmallIconCompat",
                  "(Landroid/app/Notification$Builder;Ljava/lang/Object;)Landroid/app/Notification$Builder;", false));
            }
          }
        }
      } else if (mn.name.equals("addAction") && mn.desc.equals("(Landroidx/core/app/NotificationCompat$Action;)V")) {
        InsnList pre = new InsnList();
        LabelNode lbl = new LabelNode();
        pre.add(new FieldInsnNode(GETSTATIC, "android/os/Build$VERSION", "SDK_INT", "I"));
        pre.add(new IntInsnNode(BIPUSH, 23));
        pre.add(new JumpInsnNode(IF_ICMPGE, lbl));
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new FieldInsnNode(GETFIELD, "androidx/core/app/NotificationCompatBuilder", "mBuilder", "Landroid/app/Notification$Builder;"));
        pre.add(new VarInsnNode(ALOAD, 1));
        pre.add(new MethodInsnNode(INVOKESTATIC, util, "addLegacyAction",
            "(Landroid/app/Notification$Builder;Landroidx/core/app/NotificationCompat$Action;)V", false));
        pre.add(new InsnNode(RETURN));
        pre.add(lbl);
        mn.instructions.insert(pre);
      }
    }
    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
    cn.accept(cw);
    Files.write(Paths.get(classOutPath), cw.toByteArray());
    System.out.println("Patched NotificationCompatBuilder.class OK");
  }
}
