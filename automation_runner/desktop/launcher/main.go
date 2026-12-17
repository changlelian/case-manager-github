// The launcher opens only its embedded, checksum-pinned runtime. The platform
// appends a short enrollment record, never a command or executable payload.
package main

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/binary"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
)

var digest, payloadSize string // set by build.py

func extract(archive *io.SectionReader, length int64, target string) error {
	hasher := sha256.New()
	if _, err := io.Copy(hasher, archive); err != nil {
		return err
	}
	if fmt.Sprintf("%x", hasher.Sum(nil)) != digest {
		return fmt.Errorf("安装包校验失败，请重新下载")
	}
	reader, err := zip.NewReader(archive, length)
	if err != nil {
		return err
	}
	dir, err := os.MkdirTemp(filepath.Dir(target), "setup-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(dir)
	for _, file := range reader.File {
		if !filepath.IsLocal(file.Name) || !file.Mode().IsRegular() {
			return fmt.Errorf("无效的文件名")
		}
		name := filepath.Join(dir, file.Name)
		if err = os.MkdirAll(filepath.Dir(name), 0700); err != nil {
			return err
		}
		src, err := file.Open()
		if err != nil {
			return err
		}
		dst, err := os.OpenFile(name, os.O_CREATE|os.O_WRONLY|os.O_EXCL, 0600|file.Mode().Perm()&0100)
		if err != nil {
			src.Close()
			return err
		}
		_, err = io.Copy(dst, src)
		src.Close()
		if closeErr := dst.Close(); closeErr != nil {
			return closeErr
		}
		if err != nil {
			return err
		}
	}
	if err = os.Rename(dir, target); err != nil {
		if _, statErr := os.Stat(target); statErr != nil {
			return err
		}
	}
	return nil
}

func start() error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	f, err := os.Open(exe)
	if err != nil {
		return err
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil {
		return err
	}
	tail := make([]byte, 12)
	if _, err = f.ReadAt(tail, info.Size()-12); err != nil || string(tail[4:]) != "CMNODE01" {
		return fmt.Errorf("缺少节点信息，请从平台执行节点页面下载")
	}
	length, err := strconv.ParseInt(payloadSize, 10, 64)
	offset := info.Size() - 12 - int64(binary.LittleEndian.Uint32(tail)) - length
	if err != nil || length <= 0 || offset <= 0 || len(digest) != 64 {
		return fmt.Errorf("安装包不完整")
	}
	home, err := os.UserCacheDir()
	if err != nil {
		return err
	}
	base := filepath.Join(home, "CaseManager", "runtimes")
	if err = os.MkdirAll(base, 0700); err != nil {
		return err
	}
	target := filepath.Join(base, digest[:24])
	if _, err = os.Stat(target); os.IsNotExist(err) {
		if err = extract(io.NewSectionReader(f, offset, length), length, target); err != nil {
			return err
		}
	}
	headless := runtime.GOOS == "linux" && os.Getenv("DISPLAY") == "" && os.Getenv("WAYLAND_DISPLAY") == ""
	check := len(os.Args) > 1 && os.Args[1] == "--self-test"
	var cmd *exec.Cmd
	if check || headless || (runtime.GOOS == "linux" && len(os.Args) > 1 && os.Args[1] == "--headless") {
		node := "node"
		if runtime.GOOS == "windows" {
			node = "node.exe"
		}
		entry := "headless.mjs"
		if check {
			entry = "self-test.mjs"
		}
		cmd = exec.Command(filepath.Join(target, node), filepath.Join(target, "runner", "desktop", entry))
	} else {
		app := "electron"
		if runtime.GOOS == "windows" {
			app = "electron.exe"
		}
		cmd = exec.Command(filepath.Join(target, app))
	}
	cmd.Dir = target
	cmd.Stdout, cmd.Stderr = os.Stdout, os.Stderr
	os.Unsetenv("ELECTRON_RUN_AS_NODE")
	os.Unsetenv("NODE_OPTIONS")
	os.Unsetenv("NODE_PATH")
	cmd.Env = append(os.Environ(), "CASE_RUNNER_FILE="+exe)
	return cmd.Run()
}

func main() {
	if err := start(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		if len(os.Args) == 1 {
			alert(err.Error())
		}
		os.Exit(1)
	}
}
