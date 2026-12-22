package android.os;

public class Message {
    public int what, arg1;
    public Object obj;

    public static Message obtain() { return new Message(); }
    public void recycle() { }
}
