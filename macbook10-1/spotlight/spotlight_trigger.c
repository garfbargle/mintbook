/*
 * Mintbook Spotlight Trigger — Sub-millisecond Unix socket trigger for Cmd+Space.
 *
 * Avoids ~40ms Python cold-start latency on a fanless 4.5W Core i7-7Y75 by
 * connecting directly to $XDG_RUNTIME_DIR/mintbook-spotlight.sock and sending
 * "toggle\n". If the daemon is not running yet, falls back to launching it.
 *
 * Build:
 *   gcc -O2 -Wall -Wextra spotlight_trigger.c -o macbook10-1-spotlight-toggle
 */

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

int main(int argc, char **argv) {
    const char *msg = "toggle\n";
    if (argc > 1 && strcmp(argv[1], "--show") == 0) {
        msg = "show\n";
    } else if (argc > 1 && strcmp(argv[1], "--hide") == 0) {
        msg = "hide\n";
    }

    const char *runtime = getenv("XDG_RUNTIME_DIR");
    char sock_path[256];
    if (runtime && runtime[0] != '\0') {
        snprintf(sock_path, sizeof(sock_path), "%s/mintbook-spotlight.sock", runtime);
    } else {
        snprintf(sock_path, sizeof(sock_path), "/tmp/mintbook-spotlight-%u.sock", (unsigned)getuid());
    }

    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd >= 0) {
        struct sockaddr_un addr;
        memset(&addr, 0, sizeof(addr));
        addr.sun_family = AF_UNIX;
        strncpy(addr.sun_path, sock_path, sizeof(addr.sun_path) - 1);

        if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) == 0) {
            ssize_t n = write(fd, msg, strlen(msg));
            (void)n;
            close(fd);
            return 0;
        }
        close(fd);
    }

    /* Fallback: launch daemon and show immediately */
    const char *home = getenv("HOME");
    if (home && home[0] != '\0') {
        char bin_path[512];
        snprintf(bin_path, sizeof(bin_path), "%s/.local/bin/macbook10-1-spotlight", home);
        execl(bin_path, bin_path, "--daemon-and-show", (char *)NULL);
    }
    return 1;
}
