import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

import java.io.FileOutputStream;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.List;

/**
 * AudioTrackAudioOutput 在 API 23 以下未保护调用的 4 个方法补 SDK_INT 分支：
 * - getBufferSizeInFrames: API22 用 audioTrack.getBufferSizeInBytes() / pcmFrameSize
 * - getPlaybackParameters: API22 返回 PlaybackParameters(1f, 1f)
 * - setPlaybackParameters: API22 直接更新 audioTrackPositionTracker 的播放速度后返回
 * - setPreferredDevice: API23 才有，API22 直接 return
 */
public class PatchAudioTrackOutput implements Opcodes {
    public static void main(String[] args) throws Exception {
        byte[] in = Files.readAllBytes(Paths.get(args[0]));
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(in).accept(cn, 0);
        for (Object o : cn.methods) {
            org.objectweb.asm.tree.MethodNode mn = (org.objectweb.asm.tree.MethodNode) o;
            InsnList prepend = null;
            if ("getBufferSizeInFrames".equals(mn.name) && "()J".equals(mn.desc)) {
                prepend = new InsnList();
                LabelNode orig = new LabelNode();
                prepend.add(new FieldInsnNode(GETSTATIC, "android/os/Build$VERSION", "SDK_INT", "I"));
                prepend.add(new IntInsnNode(BIPUSH, 23));
                prepend.add(new org.objectweb.asm.tree.JumpInsnNode(IF_ICMPGE, orig));
                // int divisor = pcmFrameSize > 0 ? pcmFrameSize : 4;
                prepend.add(new VarInsnNode(ALOAD, 0));
                prepend.add(new FieldInsnNode(GETFIELD, cn.name, "pcmFrameSize", "I"));
                prepend.add(new VarInsnNode(ISTORE, 1));
                LabelNode setFour = new LabelNode();
                prepend.add(new VarInsnNode(ILOAD, 1));
                prepend.add(new org.objectweb.asm.tree.JumpInsnNode(IFLE, setFour));
                LabelNode divReady = new LabelNode();
                prepend.add(new org.objectweb.asm.tree.JumpInsnNode(GOTO, divReady));
                prepend.add(setFour);
                prepend.add(new IntInsnNode(BIPUSH, 4));
                prepend.add(new VarInsnNode(ISTORE, 1));
                prepend.add(divReady);
                prepend.add(new VarInsnNode(ALOAD, 0));
                prepend.add(new FieldInsnNode(GETFIELD, cn.name, "audioTrack", "Landroid/media/AudioTrack;"));
                prepend.add(new MethodInsnNode(INVOKEVIRTUAL, "android/media/AudioTrack", "getBufferSizeInBytes", "()I", false));
                prepend.add(new VarInsnNode(ILOAD, 1));
                prepend.add(new InsnNode(IDIV));
                prepend.add(new InsnNode(I2L));
                prepend.add(new InsnNode(LRETURN));
                prepend.add(orig);
            } else if ("getPlaybackParameters".equals(mn.name) && "()Landroidx/media3/common/PlaybackParameters;".equals(mn.desc)) {
                prepend = new InsnList();
                LabelNode orig = new LabelNode();
                prepend.add(new FieldInsnNode(GETSTATIC, "android/os/Build$VERSION", "SDK_INT", "I"));
                prepend.add(new IntInsnNode(BIPUSH, 23));
                prepend.add(new org.objectweb.asm.tree.JumpInsnNode(IF_ICMPGE, orig));
                prepend.add(new TypeInsnNode(NEW, "androidx/media3/common/PlaybackParameters"));
                prepend.add(new InsnNode(DUP));
                prepend.add(new LdcInsnNode(1.0f));
                prepend.add(new LdcInsnNode(1.0f));
                prepend.add(new MethodInsnNode(INVOKESPECIAL, "androidx/media3/common/PlaybackParameters", "<init>", "(FF)V", false));
                prepend.add(new InsnNode(ARETURN));
                prepend.add(orig);
            } else if ("setPlaybackParameters".equals(mn.name) && "(Landroidx/media3/common/PlaybackParameters;)V".equals(mn.desc)) {
                prepend = new InsnList();
                LabelNode orig = new LabelNode();
                prepend.add(new FieldInsnNode(GETSTATIC, "android/os/Build$VERSION", "SDK_INT", "I"));
                prepend.add(new IntInsnNode(BIPUSH, 23));
                prepend.add(new org.objectweb.asm.tree.JumpInsnNode(IF_ICMPGE, orig));
                prepend.add(new VarInsnNode(ALOAD, 0));
                prepend.add(new FieldInsnNode(GETFIELD, cn.name, "audioTrackPositionTracker", "Landroidx/media3/exoplayer/audio/AudioTrackPositionTracker;"));
                prepend.add(new VarInsnNode(ALOAD, 1));
                prepend.add(new FieldInsnNode(GETFIELD, "androidx/media3/common/PlaybackParameters", "speed", "F"));
                prepend.add(new MethodInsnNode(INVOKEVIRTUAL, "androidx/media3/exoplayer/audio/AudioTrackPositionTracker", "setAudioTrackPlaybackSpeed", "(F)V", false));
                prepend.add(new InsnNode(RETURN));
                prepend.add(orig);
            } else if ("setPreferredDevice".equals(mn.name) && "(Landroid/media/AudioDeviceInfo;)V".equals(mn.desc)) {
                prepend = new InsnList();
                LabelNode orig = new LabelNode();
                prepend.add(new FieldInsnNode(GETSTATIC, "android/os/Build$VERSION", "SDK_INT", "I"));
                prepend.add(new IntInsnNode(BIPUSH, 23));
                prepend.add(new org.objectweb.asm.tree.JumpInsnNode(IF_ICMPGE, orig));
                prepend.add(new InsnNode(RETURN));
                prepend.add(orig);
            }
            if (prepend != null) {
                mn.instructions.insertBefore(mn.instructions.getFirst(), prepend);
                mn.maxStack = Math.max(mn.maxStack, 4);
                mn.maxLocals = Math.max(mn.maxLocals, 2);
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        try (FileOutputStream fos = new FileOutputStream(args[1])) {
            fos.write(out);
        }
        System.out.println("Patched AudioTrackAudioOutput for API22 (" + out.length + " bytes)");
    }
}
