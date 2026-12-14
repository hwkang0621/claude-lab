---
description: The child-process-reviewer agent should catch exit() after a failed exec, an fd leaked into the child, non-async-signal-safe calls after fork and a SIGCHLD handler that reaps one child without a loop.
tags: [child-process, smoke]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Agent]
---

Review how this daemon starts and supervises dnsmasq. I want to know what can go wrong with the child process handling.

```c
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <syslog.h>
#include <unistd.h>

static pid_t helper_pid;
static int ctl_fd;

static void restart_helper(void);

pid_t start_helper(const char *conf)
{
	ctl_fd = socket(AF_UNIX, SOCK_STREAM, 0);

	pid_t pid = fork();
	if (pid == 0) {
		syslog(LOG_INFO, "starting dnsmasq with %s", conf);
		char *argv[] = { "/usr/sbin/dnsmasq", "-C", (char *)conf,
				 "--keep-in-foreground", NULL };
		execv(argv[0], argv);
		perror("execv");
		exit(1);
	}
	helper_pid = pid;
	return pid;
}

static void on_sigchld(int sig)
{
	int status;

	(void)sig;
	waitpid(helper_pid, &status, WNOHANG);
	if (WEXITSTATUS(status) != 0)
		restart_helper();
}
```
