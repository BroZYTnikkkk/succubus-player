package sculpt;

import java.lang.reflect.Field;
import java.lang.reflect.Method;

public class Frame {
    static float shift;

    public static void shift(float value) { shift = value; }
    static Field field(Object owner, String name) throws NoSuchFieldException { return owner.getClass().getField(name); }
    static Method method(Object owner, String name) throws NoSuchMethodException { return owner.getClass().getMethod(name); }
}
