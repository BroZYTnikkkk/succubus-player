// Compile-time stand-in, never packed into a DEX.
package org.telegram.messenger;

public class Utilities {
    public interface Callback<T> {
        void run(T arg);
    }
}
