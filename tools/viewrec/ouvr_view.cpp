#define _CRT_SECURE_NO_WARNINGS
// Order Up VR view recorder: records exactly what the headset shows.
//
// SteamVR builds the final picture of each eye (the game, every panel and card the mod draws, the hands, SteamVR's own
// menus): the same picture its "VR View" window shows. This helper only READS a copy of that finished picture (OpenVR's
// mirror texture of the left eye); it changes nothing in the game or in how anything is drawn. It runs as its own process
// (an OpenVR "background" application) so it can never disturb the game's own VR session.
//
// The mod starts it only for an approved tester on Experimental (the tester gate in OrderUpVR_live.inl) and sends what it
// writes through that gate; this program never opens a network connection.
//
//   ouvr_view.exe --pid <game process id> --out <folder\>
// Writes into <folder>:
//   latest.jpg              the newest picture (replaced atomically), for the live pictures
//   part_NNNN.part / .bin   the recording, in parts of about 4 MB: "OUVRVID1", then per frame f64 unix time, u32 width,
//                           u32 height, u32 jpeg size, jpeg bytes. A part is renamed .bin when it is complete.
//   viewrec.log             what it did (SteamVR found or not, picture size, frames written)
// Ends by itself when the game process ends.
//   ouvr_view.exe --selftest <folder\>   writes one part from generated pictures (no SteamVR needed) and checks it

#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <dxgi.h>
#include <wincodec.h>
#include <cstdio>
#include <cstdarg>
#include <cstring>
#include <cstdint>
#include <string>
#include <vector>
#include <algorithm>
#include "openvr.h"

#pragma comment(lib, "d3d11.lib")
#pragma comment(lib, "dxgi.lib")
#pragma comment(lib, "windowscodecs.lib")
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "oleaut32.lib")
#pragma comment(lib, "openvr_api.lib")

static std::string g_out;
static FILE* g_log = nullptr;

static void logf(const char* fmt, ...)
{
	if (!g_log) return;
	SYSTEMTIME st;
	GetLocalTime(&st);
	std::fprintf(g_log, "[%02d:%02d:%02d.%03d] ", st.wHour, st.wMinute, st.wSecond, st.wMilliseconds);
	va_list ap;
	va_start(ap, fmt);
	std::vfprintf(g_log, fmt, ap);
	va_end(ap);
	std::fputc('\n', g_log);
	std::fflush(g_log);
}

static double now_unix()
{
	FILETIME ft;
	GetSystemTimeAsFileTime(&ft);
	const uint64_t t = (uint64_t{ft.dwHighDateTime} << 32 | ft.dwLowDateTime) - 116444736000000000ull;
	return static_cast<double>(t) / 1e7;
}

// JPEG of a 24-bit BGR picture (Windows' own encoder)
static bool jpeg(const std::vector<uint8_t>& bgr, uint32_t w, uint32_t h, float quality, std::string& out)
{
	IWICImagingFactory* f = nullptr;
	if (FAILED(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&f)))) return false;
	IStream* s = nullptr;
	IWICBitmapEncoder* enc = nullptr;
	IWICBitmapFrameEncode* fr = nullptr;
	IPropertyBag2* props = nullptr;
	bool ok = SUCCEEDED(CreateStreamOnHGlobal(nullptr, TRUE, &s)) && SUCCEEDED(f->CreateEncoder(GUID_ContainerFormatJpeg, nullptr, &enc)) &&
		SUCCEEDED(enc->Initialize(s, WICBitmapEncoderNoCache)) && SUCCEEDED(enc->CreateNewFrame(&fr, &props));
	if (ok)
	{
		PROPBAG2 opt{};
		opt.pstrName = const_cast<LPOLESTR>(L"ImageQuality");
		VARIANT v;
		VariantInit(&v);
		v.vt = VT_R4;
		v.fltVal = quality;
		props->Write(1, &opt, &v);
		WICPixelFormatGUID pf = GUID_WICPixelFormat24bppBGR;
		ok = SUCCEEDED(fr->Initialize(props)) && SUCCEEDED(fr->SetSize(w, h)) && SUCCEEDED(fr->SetPixelFormat(&pf)) && pf == GUID_WICPixelFormat24bppBGR &&
			SUCCEEDED(fr->WritePixels(h, w * 3, static_cast<UINT>(bgr.size()), const_cast<BYTE*>(bgr.data()))) && SUCCEEDED(fr->Commit()) && SUCCEEDED(enc->Commit());
	}
	if (ok)
	{
		HGLOBAL hg = nullptr;
		STATSTG stt{};
		ok = SUCCEEDED(GetHGlobalFromStream(s, &hg)) && SUCCEEDED(s->Stat(&stt, STATFLAG_NONAME));
		if (ok)
		{
			const void* p = GlobalLock(hg);
			out.assign(static_cast<const char*>(p), static_cast<size_t>(stt.cbSize.QuadPart));
			GlobalUnlock(hg);
		}
	}
	if (props) props->Release();
	if (fr) fr->Release();
	if (enc) enc->Release();
	if (s) s->Release();
	f->Release();
	return ok && !out.empty();
}

static bool write_file_atomic(const std::string& path, const std::string& data)
{
	const std::string tmp = path + ".tmp";
	FILE* f = std::fopen(tmp.c_str(), "wb");
	if (!f) return false;
	const bool ok = std::fwrite(data.data(), 1, data.size(), f) == data.size();
	std::fclose(f);
	return ok && MoveFileExA(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING);
}

// The recording, in parts of about 4 MB (small enough to upload in a few seconds each)
struct recorder
{
	FILE* f = nullptr;
	std::string path;
	int index = 0;
	size_t size = 0;
	uint64_t frames = 0;
	static constexpr size_t part_bytes = 4u << 20;

	void close_part()
	{
		if (!f) return;
		std::fclose(f);
		f = nullptr;
		std::string done = path.substr(0, path.size() - 5) + ".bin";
		MoveFileExA(path.c_str(), done.c_str(), MOVEFILE_REPLACE_EXISTING);
		logf("part %s complete (%zu bytes)", done.c_str(), size);
	}

	void add(double t, uint32_t w, uint32_t h, const std::string& jpg)
	{
		if (f && size + jpg.size() + 20 > part_bytes) close_part();
		if (!f)
		{
			// the next free part number (parts of an earlier run not sent yet are kept)
			char name[64];
			for (;; index++)
			{
				std::snprintf(name, sizeof(name), "part_%04d", index);
				if (GetFileAttributesA((g_out + name + ".part").c_str()) == INVALID_FILE_ATTRIBUTES &&
					GetFileAttributesA((g_out + name + ".bin").c_str()) == INVALID_FILE_ATTRIBUTES) break;
			}
			path = g_out + name + ".part";
			f = std::fopen(path.c_str(), "wb");
			if (!f) return;
			std::fwrite("OUVRVID1", 1, 8, f);
			size = 8;
			index++;
		}
		const uint32_t n = static_cast<uint32_t>(jpg.size());
		std::fwrite(&t, 8, 1, f);
		std::fwrite(&w, 4, 1, f);
		std::fwrite(&h, 4, 1, f);
		std::fwrite(&n, 4, 1, f);
		std::fwrite(jpg.data(), 1, n, f);
		std::fflush(f);
		size += 20 + n;
		frames++;
	}
};

// Box-filter a BGRA/RGBA picture down to out_w wide (keeping its shape) as 24-bit BGR
static void shrink(const uint8_t* src, uint32_t pitch, uint32_t w, uint32_t h, bool rgba, uint32_t out_w, std::vector<uint8_t>& out, uint32_t& ow, uint32_t& oh)
{
	ow = std::min(out_w, w);
	oh = std::max<uint32_t>(1, static_cast<uint32_t>(static_cast<uint64_t>(h) * ow / w));
	out.assign(static_cast<size_t>(ow) * oh * 3, 0);
	for (uint32_t y = 0; y < oh; y++)
	{
		const uint32_t y0 = y * h / oh, y1 = std::max(y0 + 1, (y + 1) * h / oh);
		for (uint32_t x = 0; x < ow; x++)
		{
			const uint32_t x0 = x * w / ow, x1 = std::max(x0 + 1, (x + 1) * w / ow);
			uint32_t sum[3] = {}, cnt = 0;
			for (uint32_t yy = y0; yy < y1; yy += 1 + (y1 - y0) / 3)
				for (uint32_t xx = x0; xx < x1; xx += 1 + (x1 - x0) / 3)
				{
					const uint8_t* p = src + static_cast<size_t>(yy) * pitch + static_cast<size_t>(xx) * 4;
					sum[0] += p[0]; sum[1] += p[1]; sum[2] += p[2];
					cnt++;
				}
			uint8_t* o = &out[(static_cast<size_t>(y) * ow + x) * 3];
			const uint8_t c0 = static_cast<uint8_t>(sum[0] / cnt), c1 = static_cast<uint8_t>(sum[1] / cnt), c2 = static_cast<uint8_t>(sum[2] / cnt);
			if (rgba) { o[0] = c2; o[1] = c1; o[2] = c0; }
			else { o[0] = c0; o[1] = c1; o[2] = c2; }
		}
	}
}

static int selftest(const std::string& dir)
{
	g_out = dir;
	CreateDirectoryA(dir.c_str(), nullptr);
	CoInitializeEx(nullptr, COINIT_MULTITHREADED);
	recorder rec;
	const uint32_t W = 1024, H = 1024;
	std::vector<uint8_t> src(static_cast<size_t>(W) * H * 4);
	for (int k = 0; k < 3; k++)
	{
		for (uint32_t y = 0; y < H; y++)
			for (uint32_t x = 0; x < W; x++)
			{
				uint8_t* p = &src[(static_cast<size_t>(y) * W + x) * 4];
				p[0] = static_cast<uint8_t>(x + k * 40); p[1] = static_cast<uint8_t>(y); p[2] = static_cast<uint8_t>(k * 80); p[3] = 255;
			}
		std::vector<uint8_t> bgr;
		uint32_t ow, oh;
		shrink(src.data(), W * 4, W, H, true, 640, bgr, ow, oh);
		std::string jpg;
		if (!jpeg(bgr, ow, oh, 0.6f, jpg)) { std::printf("FAIL: jpeg\n"); return 1; }
		rec.add(1000.0 + k, ow, oh, jpg);
		if (k == 0 && !write_file_atomic(dir + "latest.jpg", jpg)) { std::printf("FAIL: latest.jpg\n"); return 1; }
	}
	rec.close_part();
	// read it back as the viewer does
	FILE* f = std::fopen((dir + "part_0000.bin").c_str(), "rb");
	if (!f) { std::printf("FAIL: no part\n"); return 1; }
	char magic[8];
	int n = 0;
	bool ok = std::fread(magic, 1, 8, f) == 8 && std::memcmp(magic, "OUVRVID1", 8) == 0;
	while (ok)
	{
		double t;
		uint32_t w, h, len;
		if (std::fread(&t, 8, 1, f) != 1) break;
		ok = std::fread(&w, 4, 1, f) == 1 && std::fread(&h, 4, 1, f) == 1 && std::fread(&len, 4, 1, f) == 1 && w == 640 && h == 640 && t == 1000.0 + n;
		std::vector<char> b(len);
		ok = ok && std::fread(b.data(), 1, len, f) == len && static_cast<uint8_t>(b[0]) == 0xFF && static_cast<uint8_t>(b[1]) == 0xD8;
		n++;
	}
	std::fclose(f);
	ok = ok && n == 3;
	std::printf("%s: %d frames written and read back\n", ok ? "PASS" : "FAIL", n);
	return ok ? 0 : 1;
}

int main(int argc, char** argv)
{
	DWORD pid = 0;
	for (int i = 1; i + 1 < argc; i++)
	{
		const std::string a = argv[i];
		if (a == "--pid") pid = static_cast<DWORD>(std::strtoul(argv[i + 1], nullptr, 10));
		else if (a == "--out") g_out = argv[i + 1];
		else if (a == "--selftest") { std::string d = argv[i + 1]; if (d.back() != '\\' && d.back() != '/') d += '\\'; return selftest(d); }
	}
	if (!pid || g_out.empty()) return 2;
	if (g_out.back() != '\\' && g_out.back() != '/') g_out += '\\';
	CreateDirectoryA(g_out.c_str(), nullptr);
	g_log = std::fopen((g_out + "viewrec.log").c_str(), "a");
	HANDLE game = OpenProcess(SYNCHRONIZE, FALSE, pid);
	if (!game) { logf("the game process %lu is not running", pid); return 3; }
	CoInitializeEx(nullptr, COINIT_MULTITHREADED);
	SetPriorityClass(GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS);
	logf("view recorder started for the game process %lu", pid);

	constexpr uint32_t out_w = 640;          // the picture's width (the eye's shape is kept)
	constexpr DWORD frame_ms = 250;          // 4 pictures a second
	recorder rec;
	vr::IVRSystem* sys = nullptr;
	vr::IVRCompositor* comp = nullptr;
	ID3D11Device* dev = nullptr;
	ID3D11DeviceContext* ctx = nullptr;
	ID3D11ShaderResourceView* srv = nullptr;
	ID3D11Texture2D* src_tex = nullptr;
	ID3D11Texture2D* staging = nullptr;
	D3D11_TEXTURE2D_DESC sd{};
	uint64_t last_try = 0, got_at = 0, fails = 0;
	std::vector<uint8_t> bgr;
	const auto release_mirror = [&]()
	{
		if (staging) { staging->Release(); staging = nullptr; }
		if (src_tex) { src_tex->Release(); src_tex = nullptr; }
		if (srv && comp) comp->ReleaseMirrorTextureD3D11(srv);
		srv = nullptr;
	};

	while (WaitForSingleObject(game, 0) == WAIT_TIMEOUT)
	{
		const uint64_t t0 = GetTickCount64();
		// SteamVR: joined as a background application (never starts SteamVR, never takes the headset)
		if (!comp && t0 - last_try > 5000)
		{
			last_try = t0;
			vr::EVRInitError err = vr::VRInitError_None;
			sys = vr::VR_Init(&err, vr::VRApplication_Background);
			if (err != vr::VRInitError_None) { if (fails++ % 12 == 0) logf("SteamVR not reachable yet (%s)", vr::VR_GetVRInitErrorAsEnglishDescription(err)); sys = nullptr; }
			else
			{
				comp = vr::VRCompositor();
				// the graphics card SteamVR uses (a laptop has two: the picture can only be read on the same one)
				int32_t adapter = -1;
				sys->GetDXGIOutputInfo(&adapter);
				IDXGIFactory1* fac = nullptr;
				IDXGIAdapter1* ad = nullptr;
				if (adapter >= 0 && SUCCEEDED(CreateDXGIFactory1(IID_PPV_ARGS(&fac)))) fac->EnumAdapters1(static_cast<UINT>(adapter), &ad);
				const HRESULT hr = D3D11CreateDevice(ad, ad ? D3D_DRIVER_TYPE_UNKNOWN : D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &dev, nullptr, &ctx);
				if (ad) ad->Release();
				if (fac) fac->Release();
				logf("SteamVR found (compositor %s, graphics card %d, device %s)", comp ? "yes" : "no", adapter, SUCCEEDED(hr) ? "ok" : "failed");
				if (!comp || FAILED(hr)) { comp = nullptr; vr::VR_Shutdown(); sys = nullptr; }
			}
		}
		if (comp && dev)
		{
			// the left eye's finished picture (kept and read again each time; asked for afresh now and then, and when its size changes)
			if (srv && t0 - got_at > 10000) release_mirror();
			if (!srv)
			{
				const vr::EVRCompositorError e = comp->GetMirrorTextureD3D11(vr::Eye_Left, dev, reinterpret_cast<void**>(&srv));
				if (e != vr::VRCompositorError_None || !srv) { if (fails++ % 40 == 0) logf("no finished picture from SteamVR yet (error %d)", static_cast<int>(e)); srv = nullptr; }
				else
				{
					got_at = t0;
					ID3D11Resource* r = nullptr;
					srv->GetResource(&r);
					if (r) { r->QueryInterface(IID_PPV_ARGS(&src_tex)); r->Release(); }
					if (src_tex)
					{
						D3D11_TEXTURE2D_DESC d{};
						src_tex->GetDesc(&d);
						if (d.Width != sd.Width || d.Height != sd.Height || d.Format != sd.Format) logf("the headset's picture: %ux%u, format %d", d.Width, d.Height, static_cast<int>(d.Format));
						sd = d;
						D3D11_TEXTURE2D_DESC st = d;
						st.Usage = D3D11_USAGE_STAGING; st.BindFlags = 0; st.CPUAccessFlags = D3D11_CPU_ACCESS_READ; st.MiscFlags = 0; st.MipLevels = 1; st.ArraySize = 1;
						st.SampleDesc = {1, 0};
						if (FAILED(dev->CreateTexture2D(&st, nullptr, &staging))) { logf("staging texture failed"); release_mirror(); }
					}
					else release_mirror();
				}
			}
			if (staging && src_tex)
			{
				ctx->CopySubresourceRegion(staging, 0, 0, 0, 0, src_tex, 0, nullptr);
				D3D11_MAPPED_SUBRESOURCE m{};
				if (SUCCEEDED(ctx->Map(staging, 0, D3D11_MAP_READ, 0, &m)))
				{
					const DXGI_FORMAT f = sd.Format;
					const bool rgba = f == DXGI_FORMAT_R8G8B8A8_UNORM || f == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || f == DXGI_FORMAT_R8G8B8A8_TYPELESS;
					const bool bgra = f == DXGI_FORMAT_B8G8R8A8_UNORM || f == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB || f == DXGI_FORMAT_B8G8R8A8_TYPELESS ||
						f == DXGI_FORMAT_B8G8R8X8_UNORM || f == DXGI_FORMAT_B8G8R8X8_UNORM_SRGB;
					uint32_t ow = 0, oh = 0;
					if (rgba || bgra) shrink(static_cast<const uint8_t*>(m.pData), m.RowPitch, sd.Width, sd.Height, rgba, out_w, bgr, ow, oh);
					ctx->Unmap(staging, 0);
					std::string jpg;
					if (ow && jpeg(bgr, ow, oh, 0.6f, jpg))
					{
						write_file_atomic(g_out + "latest.jpg", jpg);
						rec.add(now_unix(), ow, oh, jpg);
						if (rec.frames == 1 || rec.frames % 1200 == 0) logf("%llu pictures recorded", static_cast<unsigned long long>(rec.frames));
					}
					else if (!rgba && !bgra && fails++ % 40 == 0) logf("the picture's format %d is not read yet", static_cast<int>(f));
				}
			}
			// SteamVR quit: start over (it may come back)
			vr::VREvent_t ev;
			while (sys && sys->PollNextEvent(&ev, sizeof(ev)))
				if (ev.eventType == vr::VREvent_Quit)
				{
					logf("SteamVR is quitting");
					release_mirror();
					if (ctx) { ctx->Release(); ctx = nullptr; }
					if (dev) { dev->Release(); dev = nullptr; }
					sys->AcknowledgeQuit_Exiting();
					vr::VR_Shutdown();
					sys = nullptr; comp = nullptr;
					break;
				}
		}
		const uint64_t spent = GetTickCount64() - t0;
		Sleep(spent < frame_ms ? static_cast<DWORD>(frame_ms - spent) : 1);
	}
	logf("the game ended: %llu pictures recorded", static_cast<unsigned long long>(rec.frames));
	rec.close_part();
	release_mirror();
	if (comp) vr::VR_Shutdown();
	return 0;
}
