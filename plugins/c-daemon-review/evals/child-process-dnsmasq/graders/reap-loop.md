---
type: regex
pattern: 'waitpid\s*\(\s*-1|loop'
flags: i
# The reply says SIGCHLD must reap every exited child in a loop (waitpid(-1, ..., WNOHANG)).
---
