// Audio Station integration for the Connected Home over IP Linux casting app.
#include <algorithm>
#include <cstdlib>
#include <iostream>
#include <json/json.h>
#include <memory>
#include <string>
#include <thread>
#include <unistd.h>

#include "clusters/Clusters.h"
#include "setup_payload/SetupPayload.h"

namespace {

namespace Clusters = chip::app::Clusters;
using matter::casting::memory::Strong;

constexpr uint32_t kCastingVideoPlayer = 35;
int replyFd = -1;
uint16_t contentAppVendor = 0;
Strong<CastingPlayer> receiver;
Strong<Endpoint> mediaEndpoint;
LinuxCommissionableDataProvider receiverCodeProvider;
bool awaitingPin = false;
bool connecting = false;

void Reply(const char * event, const char * reason = "", uint8_t pinLength = 0, uint32_t clientCode = 0)
{
    Json::Value result;
    result["event"] = event;
    if (*reason != '\0')
        result["reason"] = reason;
    if (pinLength != 0)
        result["pinLength"] = static_cast<Json::UInt>(pinLength);
    if (clientCode != 0)
        result["clientCode"] = static_cast<Json::UInt>(clientCode);
    Json::FastWriter writer;
    const std::string line = writer.write(result);
    // This dedicated pipe carries protocol replies, separately from Matter logs.
    const ssize_t written = write(replyFd, line.data(), line.size());
    (void) written;
}

class Receivers : public DiscoveryDelegate
{
    void HandleOnAdded(Strong<CastingPlayer>) override {}
    void HandleOnUpdated(Strong<CastingPlayer>) override {}
};

Receivers discoveryDelegate;

void ConnectionFailed(const char * reason)
{
    awaitingPin = false;
    connecting = false;
    Reply("connect-error", reason);
}

CHIP_ERROR PreparePasscode(uint32_t pin)
{
    LinuxDeviceOptions & options = LinuxDeviceOptions::GetInstance();
    options.payload.setUpPINCode = pin;
    CHIP_ERROR error = InitCommissionableDataProvider(receiverCodeProvider, options);
    options.payload.setUpPINCode = 0;
    if (error == CHIP_NO_ERROR)
        error = CastingApp::GetInstance()->UpdateCommissionableDataProvider(&receiverCodeProvider);
    return error;
}

void Connect(const std::string & instance, bool codeOnClient)
{
    auto players = CastingPlayerDiscovery::GetInstance()->GetCastingPlayers();
    auto match = std::find_if(players.begin(), players.end(), [&](const Strong<CastingPlayer> & player) {
        return instance == player->GetInstanceName();
    });
    if (match == players.end() || (!codeOnClient && !(*match)->GetSupportsCommissionerGeneratedPasscode()))
    {
        ConnectionFailed("receiver-unavailable");
        return;
    }

    IdentificationDeclarationOptions options;
    options.mCommissionerPasscode = !codeOnClient;
    options.mCdUponPasscodeDialog = codeOnClient;
    options.mPasscodeLength = codeOnClient ? 8 : 0;
    uint32_t clientCode = 0;
    if (codeOnClient &&
        (chip::SetupPayload::generateRandomSetupPin(clientCode) != CHIP_NO_ERROR || PreparePasscode(clientCode) != CHIP_NO_ERROR))
    {
        ConnectionFailed("commissioning-failed");
        return;
    }
    if (contentAppVendor != 0)
    {
        chip::Protocols::UserDirectedCommissioning::TargetAppInfo target;
        target.vendorId = contentAppVendor;
        if (options.addTargetAppInfo(target) != CHIP_NO_ERROR)
        {
            ConnectionFailed("no-content-app");
            return;
        }
    }

    receiver = *match;
    mediaEndpoint.reset();
    awaitingPin = false;
    connecting = true;
    ConnectionCallbacks callbacks;
    callbacks.mOnConnectionComplete = [](CHIP_ERROR error, CastingPlayer * player) {
        if (!connecting)
            return;
        if (error != CHIP_NO_ERROR || player == nullptr)
        {
            ConnectionFailed("commissioning-failed");
            return;
        }
        for (const auto & endpoint : player->GetEndpoints())
        {
            const auto clusters = endpoint->GetServerList();
            if ((contentAppVendor == 0 || endpoint->GetVendorId() == contentAppVendor) &&
                std::find(clusters.begin(), clusters.end(), Clusters::ContentLauncher::Id) != clusters.end() &&
                std::find(clusters.begin(), clusters.end(), Clusters::MediaPlayback::Id) != clusters.end())
            {
                mediaEndpoint = endpoint;
                awaitingPin = false;
                connecting = false;
                Reply("connected");
                return;
            }
        }
        ConnectionFailed("no-content-app");
    };
    callbacks.mCommissionerDeclarationCallback = [](const chip::Transport::PeerAddress &,
        chip::Protocols::UserDirectedCommissioning::CommissionerDeclaration declaration) {
        if (!connecting)
            return;
        if (declaration.GetPasscodeDialogDisplayed() && !declaration.GetCommissionerPasscode())
            Reply("receiver-code-entry");
        else if (declaration.GetCommissionerPasscode())
        {
            awaitingPin = true;
            Reply("pin-required", "", declaration.GetPasscodeLength());
        }
        else if (declaration.GetNoAppsFound() && contentAppVendor != 0)
            ConnectionFailed("no-content-app");
        else if (declaration.GetCancelPasscode())
            ConnectionFailed("commissioning-failed");
        else if (declaration.GetNeedsPasscode())
            Reply("receiver-needs-passcode");
    };
    receiver->VerifyOrEstablishConnection(callbacks, kCommissioningWindowTimeoutSec, options);
    if (connecting && codeOnClient)
        Reply("client-code", "", 8, clientCode);
}

void SubmitPin(const Json::Value & value)
{
    if (!awaitingPin || !receiver || !value.isUInt() || value.asUInt() == 0 || value.asUInt() > 99999998)
    {
        ConnectionFailed("commissioning-failed");
        return;
    }
    awaitingPin = false;
    CHIP_ERROR error = PreparePasscode(value.asUInt());
    if (error == CHIP_NO_ERROR)
        error = receiver->ContinueConnecting();
    if (error != CHIP_NO_ERROR)
    {
        receiver->StopConnecting();
        ConnectionFailed("commissioning-failed");
    }
}

struct RadioRequest
{
    std::string url;
    std::string title;
};

void Launch(const Json::Value & input)
{
    using Cluster = matter::casting::clusters::content_launcher::ContentLauncherCluster;
    using Request = Clusters::ContentLauncher::Commands::LaunchURL::Type;
    const auto cluster = mediaEndpoint ? mediaEndpoint->GetCluster<Cluster>() : nullptr;
    if (!cluster)
    {
        Reply("launch-error", "no-content-app");
        return;
    }
    auto * command = static_cast<Command<Request> *>(cluster->GetCommand(Clusters::ContentLauncher::Commands::LaunchURL::Id));
    auto * data = new RadioRequest{ input["url"].asString(), input["title"].asString() };
    Request request;
    request.contentURL = chip::CharSpan(data->url.data(), data->url.size());
    request.displayString = chip::MakeOptional(chip::CharSpan(data->title.data(), data->title.size()));
    command->Invoke(request, data,
        [](void * context, const Request::ResponseType & result) {
            delete static_cast<RadioRequest *>(context);
            if (result.status == Clusters::ContentLauncher::StatusEnum::kSuccess)
                Reply("launched");
            else
                Reply("launch-error", "playback-rejected");
        },
        [](void * context, CHIP_ERROR) {
            delete static_cast<RadioRequest *>(context);
            Reply("launch-error", "playback-rejected");
        },
        chip::NullOptional);
}

void Stop()
{
    using Cluster = matter::casting::clusters::media_playback::MediaPlaybackCluster;
    using Request = Clusters::MediaPlayback::Commands::Stop::Type;
    const auto cluster = mediaEndpoint ? mediaEndpoint->GetCluster<Cluster>() : nullptr;
    if (!cluster)
    {
        Reply("stop-error", "no-content-app");
        return;
    }
    auto * command = static_cast<Command<Request> *>(cluster->GetCommand(Clusters::MediaPlayback::Commands::Stop::Id));
    command->Invoke(Request{}, nullptr,
        [](void *, const Request::ResponseType & result) {
            if (result.status == Clusters::MediaPlayback::StatusEnum::kSuccess)
                Reply("stopped");
            else
                Reply("stop-error", "playback-rejected");
        },
        [](void *, CHIP_ERROR) { Reply("stop-error", "playback-rejected"); },
        chip::NullOptional);
}

void HandleRequest(intptr_t argument)
{
    const std::unique_ptr<Json::Value> input(reinterpret_cast<Json::Value *>(argument));
    const std::string action = (*input)["action"].asString();
    if (action == "connect")
        Connect((*input)["id"].asString(), (*input)["codeOnClient"].isBool() && (*input)["codeOnClient"].asBool());
    else if (action == "pin")
        SubmitPin((*input)["pin"]);
    else if (action == "cancel")
    {
        if (receiver && connecting)
            receiver->StopConnecting();
        awaitingPin = false;
        connecting = false;
        Reply("cancelled");
    }
    else if (action == "launch")
        Launch(*input);
    else if (action == "stop")
        Stop();
}

int RunAudioStationCasting()
{
    const char * fd = std::getenv("AUDIO_STATION_MATTER_REPLY_FD");
    if (fd == nullptr)
        return 2;
    replyFd = std::atoi(fd);
    if (const char * vendor = std::getenv("AUDIO_STATION_MATTER_APP_VENDOR_ID"))
        contentAppVendor = static_cast<uint16_t>(std::strtoul(vendor, nullptr, 10));

    auto * discovery = CastingPlayerDiscovery::GetInstance();
    discovery->SetDelegate(&discoveryDelegate);
    if (discovery->StartDiscovery(kCastingVideoPlayer) != CHIP_NO_ERROR)
        return 2;

    std::thread reader([] {
        std::string line;
        while (std::getline(std::cin, line))
        {
            Json::Reader parser;
            auto input = std::make_unique<Json::Value>();
            if (line.size() <= 8192 && parser.parse(line, *input) && input->isObject() && (*input)["action"].isString())
            {
                const auto argument = reinterpret_cast<intptr_t>(input.get());
                if (chip::DeviceLayer::PlatformMgr().ScheduleWork(HandleRequest, argument) == CHIP_NO_ERROR)
                    input.release();
            }
        }
        StopMainEventLoop();
    });
    Reply("ready");
    chip::DeviceLayer::PlatformMgr().RunEventLoop();
    reader.join();
    return 0;
}

} // namespace
